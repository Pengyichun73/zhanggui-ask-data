<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { managementApi, runCatalogCommand } from '../../../services/catalog-management'
import { specLabel, type CatalogDetail } from '../types'
import AppSelect from '../../../components/AppSelect.vue'

const props = defineProps<{ detail: CatalogDetail; blocked: boolean }>()
const emit = defineEmits<{ saved: [value: { sku_id: string; catalog_version: number }] }>()
const id = ref('')
const input = ref('')
const source = ref('')
const url = ref('')
const excerpt = ref('')
const page = ref<number | null>(null)
const spec = computed(() => props.detail.specifications.find(item => item.id === id.value))
const review = ref(false)
const error = ref('')

watch([spec, () => props.detail.catalog_version], () => {
  review.value = false
  input.value = ''
  source.value = ''
  url.value = ''
  excerpt.value = ''
  page.value = null
  error.value = ''
}, { flush: 'sync' })

async function submit() {
  if (!spec.value || props.blocked) return
  if (spec.value.value_type === 'boolean' && !input.value) { error.value = '请选择核对后的值。'; return }
  if (!review.value) { review.value = true; return }
  const sku = props.detail.sku_id
  const attr = spec.value.id
  const value = spec.value.value_type === 'boolean' ? input.value === 'true' : input.value.trim()
  try {
    const receipt = await runCatalogCommand('catalog.spec.review', {
      expected_version: props.detail.catalog_version,
      value,
      unit: spec.value.canonical_unit,
      source_title: source.value.trim(),
      source_url: url.value.trim(),
      page: page.value,
      excerpt: excerpt.value.trim(),
      reviewed: true,
    }, payload => managementApi.reviewCatalogSpec(sku, attr, payload))
    emit('saved', receipt)
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '请核对原请求回执。'
    review.value = false
  }
}
</script>

<template>
  <details class="spec-review-card">
    <summary class="spec-review-summary">
      <span>厂商规格核验（维护有来源的技术规格）</span>
      <span class="spec-ver-badge">目录版本 v{{ detail.catalog_version }}</span>
    </summary>
    <form class="spec-form" @submit.prevent="submit" @input="review = false">
      <fieldset class="spec-form-grid" :disabled="blocked">
        <div class="field full-span">
          <span>选择要核对的规格</span>
          <AppSelect
            v-model="id"
            aria-label="选择要核对的规格"
            required
            :options="[{ value: '', label: '请选择', disabled: true }, ...detail.specifications.map(item => ({ value: item.id, label: `${item.label} · ${specLabel(item)}` }))]"
          />
        </div>

        <template v-if="spec">
          <div class="field">
            <span>核对后的值 {{ spec.canonical_unit }}</span>
            <AppSelect
              v-if="spec.value_type === 'boolean'"
              v-model="input"
              aria-label="核对后的布尔值"
              required
              :options="[{ value: '', label: '请选择', disabled: true }, { value: 'true', label: '是' }, { value: 'false', label: '否' }]"
            />
            <div v-else class="input-box">
              <input v-model="input" :aria-label="`核对后的值 ${spec.canonical_unit ?? ''}`" required maxlength="255" :pattern="spec.value_type === 'number' ? '-?[0-9]{1,16}(\\.[0-9]{1,8})?' : undefined" />
            </div>
          </div>

          <div class="field">
            <label for="spec-page">PDF 物理页码</label>
            <div class="input-box"><input id="spec-page" v-model.number="page" type="number" required min="1" max="100000" /></div>
          </div>

          <div class="field">
            <label for="spec-source">厂商资料标题</label>
            <div class="input-box"><input id="spec-source" v-model="source" required maxlength="255" /></div>
          </div>

          <div class="field">
            <label for="spec-url">厂商 HTTPS 出处</label>
            <div class="input-box"><input id="spec-url" v-model="url" type="url" required /></div>
          </div>

          <div class="field full-span">
            <label for="spec-excerpt">支持该值的原文</label>
            <div class="input-box"><textarea id="spec-excerpt" v-model="excerpt" rows="2" required maxlength="2048" /></div>
          </div>

          <p v-if="review" class="review-banner full-span" role="status">
            请核对 {{ detail.model_code }} 的「{{ spec.label }}」：{{ specLabel(spec) }} → {{ spec.value_type === 'boolean' ? (input === 'true' ? '是' : '否') : input }} {{ spec.canonical_unit }}，依据《{{ source }}》第 {{ page }} 页。
          </p>

          <div class="full-span">
            <button class="spec-btn-primary" type="submit">{{ review ? '已人工核对，确认登记' : '预览变更' }}</button>
          </div>
        </template>
      </fieldset>
    </form>
    <p v-if="error" class="spec-error" role="alert">{{ error }}</p>
  </details>
</template>

<style scoped>
.spec-review-card {
  padding: 18px 20px;
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  border-radius: 12px;
}
.spec-review-summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  cursor: pointer;
  font-size: 15px;
  font-weight: 600;
  color: var(--color-text);
}
.spec-ver-badge {
  font-family: var(--font-mono);
  font-size: 11.5px;
  font-weight: 600;
  padding: 2px 8px;
  border-radius: 999px;
  background: var(--color-selected);
  color: var(--color-primary);
  border: 1px solid var(--color-primary-border);
}
.spec-form {
  margin-top: 14px;
}
.spec-form-grid {
  min-width: 0;
  border: 0;
  padding: 0;
  margin: 0;
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.field {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.full-span {
  grid-column: 1 / -1;
}
.field label,
.field > span {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--color-secondary);
}
.input-box {
  display: flex;
  align-items: center;
  background: var(--color-surface);
  border: 1px solid var(--color-border-strong);
  border-radius: 8px;
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: var(--color-primary);
  box-shadow: 0 0 0 3px color-mix(in srgb, var(--color-primary) 12%, transparent);
}
.input-box input,
.input-box textarea {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: var(--color-text);
  padding: 8px 0;
}
.input-box input:focus,
.input-box input:focus-visible,
.input-box textarea:focus,
.input-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.review-banner {
  margin: 0;
  padding: 11px 14px;
  border-radius: 8px;
  background: var(--color-selected);
  border: 1px solid var(--color-primary-border);
  border-left: 4px solid var(--color-primary);
  color: var(--color-primary-hover);
  font-size: 13px;
}
.spec-btn-primary {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 34px;
  padding: 0 14px;
  border-radius: 8px;
  border: 1px solid var(--color-primary);
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 13px;
  font-weight: 600;
  cursor: pointer;
}
.spec-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover);
  border-color: var(--color-primary-hover);
}
.spec-error {
  margin: 10px 0 0;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--color-danger-bg);
  border: 1px solid var(--color-danger-border);
  color: var(--color-danger);
  font-size: 12.5px;
}
@container maintenance (max-width: 720px) {
  .spec-review-card { padding: 14px; }
  .spec-review-summary { min-height: 44px; flex-wrap: wrap; }
  .spec-btn-primary { min-height: 44px; height: auto; white-space: normal; width: 100%; }
  .input-box input, .input-box textarea { font-size: 16px; }
  .spec-form-grid {
    grid-template-columns: 1fr;
  }
}
</style>
