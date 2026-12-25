<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { resolveBaseUrl } from '../../../services/analytics'
import { catalogClient, catalogMediaUrl, readGallery } from '../../../services/catalog'
import { catalogWriting, loadCatalogCommand, managementApi, pendingCatalogCommand, readCatalogAccess, recoverCatalogCommand, retryCatalogCommand, runCatalogCommand } from '../../../services/catalog-management'
import { useCatalogRead } from '../useCatalogRead'
import type { CatalogGallery } from '../types'
import { blueprintLabel, blueprintOrder, getSchematicSvg, resolveBlueprintKey } from '../blueprints'
import AppSelect from '../../../components/AppSelect.vue'
import CatalogGovernance from './CatalogGovernance.vue'
import SpecReview from './SpecReview.vue'

const props = defineProps<{ skuId: string | null }>()
const access = useCatalogRead(readCatalogAccess, () => 'catalog-admin-access')
const metadata = useCatalogRead(signal => catalogClient.metadata(null, signal), () => access.data.value?.can_manage ? 'admin-categories' : null)
const read = useCatalogRead(async signal => {
  const detail = await catalogClient.detail(props.skuId!, signal)
  const gallery = access.data.value?.media_enabled ? readGallery(await managementApi.getCatalogGallery(props.skuId!, signal))
    : { sku_id: detail.sku_id, catalog_version: detail.catalog_version, images: [] }
  if (detail.catalog_version !== gallery.catalog_version) throw new Error('读取期间目录版本已变化，请重新读取后编辑。')
  return { detail, gallery }
}, () => access.data.value?.can_manage && props.skuId ? props.skuId : null)

const empty = () => ({ name: '', brand: '', model_code: '', series: '', variant_label: '', description: '', source_title: '', source_url: '', source_note: '', category_id: '' })
const form = ref(empty())
const expectedVersion = ref(0)
const gallery = ref<CatalogGallery | null>(null)
const ordered = ref<string[]>([])
const defaultId = ref('')
const review = ref<Record<string, unknown> | null>(null)
const justSaved = ref(false)
const error = ref('')
const notice = ref('')
const queued = ref<{ file: File; status: string; message: string }[]>([])
const imageNote = ref('')
const imageLicense = ref('')
const imageSource = ref('')
const rights = ref(false)
const uploading = ref(false)
const enriching = ref(false)
const deleting = ref('')
const dragOver = ref(false)
const galleryStale = ref(false)
let active = true

const blocked = computed(() => catalogWriting.value || uploading.value || !!pendingCatalogCommand.value || galleryStale.value)
const images = computed(() => ordered.value.flatMap(id => gallery.value?.images.filter(image => image.id === id) ?? []))
const defaultPreviewImage = computed(() => images.value.find(image => image.id === defaultId.value) ?? images.value[0] ?? null)
const blueprint = computed(() => form.value.category_id ? resolveBlueprintKey(form.value.category_id, metadata.data.value?.items.find(item => item.id === form.value.category_id)?.name ?? '') : null)
const categoryOptions = computed(() => metadata.data.value?.items.map(category => ({ value: category.id, label: category.name })) ?? [])
const blueprintChoices = computed(() => [...(metadata.data.value?.items ?? [])].sort((first, second) => blueprintOrder(first.id) - blueprintOrder(second.id)).map(category => {
  const id = resolveBlueprintKey(category.id, category.name)
  return { category, id, label: blueprintLabel(id) }
}))
const currentCategory = computed(() => metadata.data.value?.items.find(item => item.id === form.value.category_id))
const currentBlueprintLabel = computed(() => blueprintLabel(blueprint.value))
const blueprintNotice = ref('')

const workflowStep = computed(() => {
  if (review.value) return 2
  if (justSaved.value) return 3
  return 1
})

const requiredReadiness = computed(() => {
  const fields = [
    form.value.name,
    form.value.brand,
    form.value.model_code,
    form.value.source_title,
    form.value.source_note,
    form.value.description,
    ...(props.skuId ? [] : [form.value.category_id]),
  ]
  const filled = fields.filter(value => value.trim().length > 0).length
  const total = fields.length
  const pct = total ? Math.round((filled / total) * 100) : 0
  return { filled, total, pct }
})

function queueProgress(status: string): { pct: number; tone: 'brand' | 'green' | 'warning' } {
  if (status === '已上传') return { pct: 100, tone: 'green' }
  if (status === '上传中') return { pct: 68, tone: 'brand' }
  if (status === '待核对') return { pct: 100, tone: 'warning' }
  return { pct: 15, tone: 'brand' }
}

function selectBlueprint(categoryId: string, label: string) {
  if (props.skuId || blocked.value || review.value || !metadata.data.value?.items.some(category => category.id === categoryId)) return
  form.value.category_id = categoryId
  justSaved.value = false
  blueprintNotice.value = `已切换至${label}品类，蓝图仅作为无实拍图时的默认外观。`
}
function focusGallery() { document.getElementById('product-gallery-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
const dirtyGallery = computed(() => gallery.value && (defaultId.value !== gallery.value.images.find(image => image.isDefault)?.id || ordered.value.join(',') !== gallery.value.images.map(image => image.id).join(',')))

watch(() => read.data.value, value => {
  if (!value) return
  const item = value.detail
  form.value = { name: item.name, brand: item.brand, model_code: item.model_code, series: item.series ?? '', variant_label: item.variant_label ?? '', description: item.description,
    source_title: item.source_title, source_url: item.source_url ?? '', source_note: item.source_note, category_id: item.category_id }
  expectedVersion.value = item.catalog_version
  setGallery(value.gallery)
  review.value = null
})
watch(() => props.skuId, () => { form.value = empty(); review.value = null; justSaved.value = false; gallery.value = null; queued.value = []; error.value = ''; notice.value = ''; deleting.value = '' })

function setGallery(value: CatalogGallery) { gallery.value = value; galleryStale.value = false; expectedVersion.value = value.catalog_version; ordered.value = value.images.map(image => image.id); defaultId.value = value.images.find(image => image.isDefault)?.id ?? '' }
async function refreshGallery() {
  if (!props.skuId) return
  galleryStale.value = true
  try { const value = readGallery(await managementApi.getCatalogGallery(props.skuId)); if (active) setGallery(value) }
  catch (failure) { if (active) error.value = failure instanceof Error ? failure.message : '图库展示刷新失败，已确认的写入不会重新发送。'; throw failure }
}
function failedImage(event: Event) { if (event.target instanceof HTMLImageElement) event.target.classList.add('failed') }

function prepare() {
  error.value = ''
  justSaved.value = false
  const { category_id, ...fields } = form.value
  review.value = { ...fields, series: fields.series || null, variant_label: fields.variant_label || null, source_url: fields.source_url || null,
    ...(props.skuId ? { expected_version: expectedVersion.value } : { category_id }) }
}

async function saved(value: { sku_id: string; catalog_version: number }) {
  notice.value = `服务器已确认目录版本 ${value.catalog_version}；未写入订单或知识库。`
  review.value = null
  justSaved.value = true
  if (props.skuId !== value.sku_id) window.location.hash = `/catalog/manage?sku_id=${encodeURIComponent(value.sku_id)}`
  else await read.refresh()
}

async function save() {
  if (!review.value || blocked.value) return
  const payload = { ...review.value }
  const identifier = props.skuId
  error.value = ''
  try { await saved(await runCatalogCommand(identifier ? 'update' : 'create', payload, input => identifier ? managementApi.updateCatalogProduct(identifier, input) : managementApi.createCatalogProduct(input))) }
  catch (failure) { error.value = failure instanceof Error ? failure.message : '管理请求未完成，请核对。' }
}

function files(values: FileList | File[]) {
  error.value = ''
  if (blocked.value) return
  const list = Array.from(values)
  if (list.length + (gallery.value?.images.length ?? 0) > 12 || list.some(file => file.size > 2 * 1024 * 1024 || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type))) {
    error.value = '每张图片最多2MiB，仅PNG/JPEG/WebP，图库合计最多12张。'
    return
  }
  queued.value = list.map(file => ({ file, status: '待上传', message: '' }))
}
function picked(event: Event) { if (event.target instanceof HTMLInputElement && event.target.files) files(event.target.files) }
function dropped(event: DragEvent) { dragOver.value = false; if (event.dataTransfer?.files) files(event.dataTransfer.files) }

async function upload() {
  if (!props.skuId || blocked.value || !queued.value.length || !rights.value || !imageNote.value.trim() || !imageLicense.value.trim()) return
  const id = props.skuId
  const source = { source_url: imageSource.value || null, source_note: imageNote.value, license: imageLicense.value }
  uploading.value = true; error.value = ''; notice.value = ''
  try {
    for (const item of queued.value) {
      if (!active) break
      if (item.status === '已上传') continue
      item.status = '上传中'
      try {
        const result = await runCatalogCommand('upload', { ...source, expected_version: expectedVersion.value, alt: form.value.name.slice(0, 230) + ' 商品图片' }, input => managementApi.uploadCatalogImage(id, item.file, input))
        item.status = '已上传'
        expectedVersion.value = result.catalog_version
        if (!active) break
        await refreshGallery()
      } catch (failure) { if (item.status !== '已上传') item.status = '待核对'; item.message = failure instanceof Error ? failure.message : '上传未确认。'; throw failure }
    }
    if (active) notice.value = '本批已确认图片处理完毕，请核对默认图与顺序；尚未确认的项目不会自动重试。'
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '上传已暂停。' }
  finally { uploading.value = false }
}

function move(index: number, step: number) {
  if (blocked.value || index + step < 0 || index + step >= ordered.value.length) return
  const value = ordered.value.splice(index, 1)[0]!
  ordered.value.splice(index + step, 0, value)
}

async function saveGallery() {
  if (!props.skuId || blocked.value || !gallery.value?.images.length) return
  const id = props.skuId
  error.value = ''
  try {
    await runCatalogCommand('gallery', { expected_version: expectedVersion.value, ordered_image_ids: [...ordered.value], default_image_id: defaultId.value }, input => managementApi.updateCatalogGallery(id, input))
    notice.value = '服务器已确认图片顺序与默认预览。'
    justSaved.value = true
    await refreshGallery()
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '图库变更未确认。' }
}

async function remove() {
  if (!props.skuId || !deleting.value || blocked.value) return
  const id = props.skuId, imageId = deleting.value
  error.value = ''
  try {
    await runCatalogCommand('delete-image', { expected_version: expectedVersion.value }, input => managementApi.deleteCatalogImage(id, imageId, input))
    deleting.value = ''; notice.value = '服务器已移除此图片关联，原图片读取入口失效。'; await refreshGallery()
  } catch (failure) { error.value = failure instanceof Error ? failure.message : '删除未确认。' }
}

async function runAiEnrich() {
  if (!props.skuId || blocked.value || enriching.value) return
  enriching.value = true
  error.value = ''
  notice.value = ''
  try {
    const resp = await fetch(`${resolveBaseUrl()}/api/v1/catalog/admin/skus/${encodeURIComponent(props.skuId)}/enrich`, {
      method: 'POST',
      credentials: 'include',
      headers: {
        'Content-Type': 'application/json',
        'x-catalog-intent': 'catalog-admin.v1',
      },
      body: JSON.stringify({ overwrite_description: false }),
    })
    const data = await resp.json() as { description_updated?: boolean; specs_added?: number; catalog_version?: number; detail?: string; message?: string }
    if (!resp.ok) throw new Error(data.message || data.detail || 'AI 补全失败')
    notice.value = `AI 补全完成：${data.description_updated ? '已生成约100字商品简介，' : ''}新增 ${data.specs_added ?? 0} 条规格（当前目录版本 v${data.catalog_version ?? expectedVersion.value}）。`
    await read.refresh()
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : 'AI 补全失败，请稍后重试。'
  } finally {
    enriching.value = false
  }
}

async function recover(retry = false) {
  error.value = ''
  try { const result = await (retry ? retryCatalogCommand() : recoverCatalogCommand()); queued.value = []; await saved(result) }
  catch (failure) { error.value = failure instanceof Error ? failure.message : '原请求状态暂不可确认。' }
}

onMounted(loadCatalogCommand)
onBeforeUnmount(() => { active = false })
</script>

<template>
  <div class="catalog-admin" @error.capture="failedImage">
    <section v-if="access.loading.value" class="cm-panel state-panel" role="status">
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前身份的商品目录管理权限。</p>
    </section>

    <section v-else-if="access.error.value || !access.data.value?.can_manage" class="cm-panel state-panel">
      <h2>商品管理未开放或没有权限</h2>
      <p>普通选型用户不显示商品写入入口。页面不以本地开关替代服务端权限。</p>
      <div class="inline-actions">
        <button type="button" class="cm-btn" @click="access.refresh">重新读取权限</button>
        <a class="cm-btn cm-btn-primary" href="#/catalog">返回目录</a>
      </div>
    </section>

    <template v-else>
      <header class="view-header">
        <div>
          <span class="cm-eyebrow">CATALOG MANAGEMENT · OPTIMISTIC LOCK</span>
          <h1>{{ skuId ? '维护商品与图库' : '商品目录管理' }}</h1>
          <p>管理员可维护目录、图库及有厂商依据的规格；所有写入均执行乐观锁版本校验。</p>
        </div>
        <div class="inline-actions">
          <span v-if="skuId" class="cm-badge info mono">目录版本 v{{ expectedVersion }} · 写保护就绪</span>
          <button v-if="skuId" type="button" class="cm-btn cm-btn-primary" :disabled="blocked || enriching" @click="runAiEnrich">
            {{ enriching ? 'AI 抽取中…' : 'AI 补全简介与规格' }}
          </button>
          <a class="cm-btn" href="#/catalog/manage">返回待办与新建商品</a>
        </div>
      </header>

      <!-- 3-Step Workflow + Live Required Readiness Ribbon -->
      <section class="cm-panel workflow-ribbon" aria-label="编辑流程与必填完整度">
        <div class="wf-steps">
          <div :class="['wf-step', { 'is-active': workflowStep === 1, 'is-done': workflowStep > 1 }]">
            <span class="wf-step-num">{{ workflowStep > 1 ? '✓' : '1' }}</span>
            <span>基础信息与依据</span>
          </div>
          <span class="wf-arrow" aria-hidden="true">→</span>
          <div :class="['wf-step', { 'is-active': workflowStep === 2, 'is-done': workflowStep > 2 }]">
            <span class="wf-step-num">{{ workflowStep > 2 ? '✓' : '2' }}</span>
            <span>审阅变更核对</span>
          </div>
          <span class="wf-arrow" aria-hidden="true">→</span>
          <div :class="['wf-step', { 'is-active': workflowStep === 3 }]">
            <span class="wf-step-num">3</span>
            <span>乐观锁写入与图库发布</span>
          </div>
        </div>
        <div class="readiness-meter">
          <span class="readiness-label">必填完整度 {{ requiredReadiness.filled }}/{{ requiredReadiness.total }} ({{ requiredReadiness.pct }}%)</span>
          <div class="readiness-track">
            <div :class="['readiness-fill', { 'is-full': requiredReadiness.pct === 100 }]" :style="{ width: `${requiredReadiness.pct}%` }"></div>
          </div>
        </div>
      </section>

      <section v-if="pendingCatalogCommand" class="cm-alert warning" role="status">
        <div>
          <strong>原管理请求回执待核对</strong>
          <p>请先读取原请求或使用当前页面保留的原请求重试，不会自动创建另一笔。</p>
        </div>
        <div class="inline-actions">
          <button class="cm-btn cm-btn-sm" type="button" :disabled="catalogWriting" @click="recover()">读取原请求回执</button>
          <button class="cm-btn cm-btn-sm" type="button" :disabled="catalogWriting" @click="recover(true)">使用原请求重试</button>
        </div>
      </section>

      <p v-if="error" class="cm-alert danger" role="alert">{{ error }}</p>
      <p v-if="notice" class="cm-alert success" role="status">{{ notice }}</p>

      <section v-if="galleryStale" class="cm-alert warning" role="status">
        <p>写入回执已确认，但图库展示尚未刷新。请先读取最新图库，不要重复上传。</p>
        <button type="button" class="cm-btn cm-btn-sm" :disabled="catalogWriting || uploading" @click="refreshGallery().catch(() => {})">重新读取图库</button>
      </section>

      <section v-if="read.loading.value || metadata.loading.value" class="cm-panel state-panel" role="status">
        <p>正在读取当前目录和版本…</p>
      </section>

      <section v-if="read.error.value || metadata.error.value" class="cm-alert danger" role="alert">
        <p>{{ read.error.value?.message ?? metadata.error.value?.message }}</p>
        <button class="cm-btn cm-btn-sm" type="button" :disabled="blocked" @click="read.refresh(); metadata.refresh()">重新读取，不覆盖服务器</button>
      </section>

      <SpecReview v-if="read.data.value" :detail="read.data.value.detail" :blocked="blocked" @saved="saved" />

      <!-- Dual Column Studio: Left Form + Right Live Preview & Gallery -->
      <div class="catalog-studio-grid">
        <!-- Left: Product Form & Review Confirm -->
        <form v-if="metadata.data.value && (!skuId || read.data.value)" class="cm-panel studio-card" @submit.prevent="prepare">
          <div class="section-head">
            <h2>商品主档案与来源依据</h2>
            <span class="cm-badge success mono">{{ skuId ? skuId : '新建独立商品' }}</span>
          </div>

          <fieldset class="form-fieldset" :disabled="blocked || !!review">
            <div class="field">
              <label>
                <span>品类蓝图（无实拍图时的默认外观）</span>
                <span class="field-tick">{{ currentCategory ? `当前：${currentCategory.name}` : '未选类目' }}</span>
              </label>
              <template v-if="!skuId">
                <p v-if="blueprintNotice" class="cm-badge info" role="status">{{ blueprintNotice }}</p>
                <div class="blueprint-grid" role="group" aria-label="选择商品类目和默认外观蓝图">
                  <button
                    v-for="choice in blueprintChoices"
                    :key="choice.category.id"
                    type="button"
                    :class="['blueprint-card', { 'is-selected': form.category_id === choice.category.id }]"
                    :aria-pressed="form.category_id === choice.category.id"
                    :disabled="blocked || !!review"
                    @click="selectBlueprint(choice.category.id, choice.category.name)"
                  >
                    <span class="blueprint-art" aria-hidden="true" v-html="getSchematicSvg(choice.id)"></span>
                    <span>{{ choice.category.name }}</span>
                  </button>
                </div>
                <p v-if="!blueprintChoices.length" class="muted-small">类目尚不可读，请使用上方重新读取入口。</p>
              </template>
              <div v-else class="blueprint-inline">
                <span class="blueprint-art-sm" aria-hidden="true" v-html="getSchematicSvg(blueprint)"></span>
                <div class="blueprint-inline-text">
                  <strong>{{ currentCategory?.name ?? '当前类目' }} · {{ currentBlueprintLabel }}蓝图</strong>
                  <small>无商品图时显示品类示意，不代表实物，不写入技术规格。</small>
                </div>
                <button type="button" class="cm-btn cm-btn-sm" @click="focusGallery">前往上传实拍图</button>
              </div>
            </div>

            <div class="form-grid-2">
              <div class="field">
                <label>
                  <span>细分类目 *</span>
                  <span v-if="form.category_id" class="field-tick">✓</span>
                </label>
                <AppSelect v-model="form.category_id" :options="categoryOptions" :disabled="!!skuId || blocked || !!review" required aria-label="细分类目" placeholder="选择已登记类目" />
              </div>
              <div class="field">
                <label for="cm-name">
                  <span>商品名称 *</span>
                  <span v-if="form.name.trim()" class="field-tick">✓</span>
                </label>
                <div class="input-box"><input id="cm-name" v-model="form.name" required maxlength="255" placeholder="如：智净 Pro 商用洗烘一体机 10kg" /></div>
              </div>
              <div class="field">
                <label for="cm-brand">
                  <span>品牌 *</span>
                  <span v-if="form.brand.trim()" class="field-tick">✓</span>
                </label>
                <div class="input-box"><input id="cm-brand" v-model="form.brand" required maxlength="128" /></div>
              </div>
              <div class="field">
                <label for="cm-model">
                  <span>型号编码 *</span>
                  <span v-if="form.model_code.trim()" class="field-tick">✓</span>
                </label>
                <div class="input-box"><input id="cm-model" v-model="form.model_code" class="mono" required maxlength="191" /></div>
              </div>
              <div class="field">
                <label for="cm-series"><span>系列</span></label>
                <div class="input-box"><input id="cm-series" v-model="form.series" maxlength="128" /></div>
              </div>
              <div class="field">
                <label for="cm-variant"><span>型号说明</span></label>
                <div class="input-box"><input id="cm-variant" v-model="form.variant_label" maxlength="128" /></div>
              </div>
              <div class="field">
                <label for="cm-src-title">
                  <span>厂商依据标题 *</span>
                  <span v-if="form.source_title.trim()" class="field-tick">✓</span>
                </label>
                <div class="input-box"><input id="cm-src-title" v-model="form.source_title" required maxlength="255" /></div>
              </div>
              <div class="field">
                <label for="cm-src-url"><span>厂商来源 URL</span></label>
                <div class="input-box"><input id="cm-src-url" v-model="form.source_url" type="url" maxlength="2048" placeholder="可留空；仅允许厂商 HTTPS 域名" /></div>
              </div>
            </div>

            <div class="field">
              <label for="cm-desc">
                <span>商品概述</span>
                <span v-if="form.description.trim()" class="field-tick">✓</span>
              </label>
              <div class="textarea-box"><textarea id="cm-desc" v-model="form.description" maxlength="8000" rows="3" /></div>
            </div>

            <div class="field">
              <label for="cm-src-note">
                <span>来源核验说明 *</span>
                <span v-if="form.source_note.trim()" class="field-tick">✓</span>
              </label>
              <div class="textarea-box"><textarea id="cm-src-note" v-model="form.source_note" required maxlength="8000" rows="2" /></div>
            </div>

            <div class="form-footer">
              <span class="muted-small">提交前将生成结构化核对卡；技术参数未登记时保持未知，不自动补齐。</span>
              <button class="cm-btn cm-btn-primary" type="submit">生成变更核对卡</button>
            </div>
          </fieldset>

          <!-- Pre-Submit Review Diff Box -->
          <section v-if="review" class="review-box">
            <div class="section-head">
              <h3>提交前二次核对（乐观锁校验）</h3>
              <span v-if="skuId" class="cm-badge info mono">expected_version: {{ expectedVersion }}</span>
            </div>
            <dl class="review-dl">
              <div v-for="(value, field) in review" :key="field">
                <dt>{{ ({ name: '名称', brand: '品牌', model_code: '型号', series: '系列', variant_label: '型号说明', description: '商品概述', source_title: '厂商依据标题', source_url: '厂商链接', source_note: '来源说明', category_id: '类目', expected_version: '基准版本' } as Record<string, string>)[field] ?? '目录字段' }}</dt>
                <dd>{{ value ?? '未填写' }}</dd>
              </div>
            </dl>
            <div class="inline-actions">
              <button class="cm-btn cm-btn-primary" type="button" :disabled="blocked" @click="save">
                <span v-if="catalogWriting" class="spinner" aria-hidden="true"></span>
                <span>{{ catalogWriting ? '正在校验乐观锁并写入…' : '确认写入目录' }}</span>
              </button>
              <button class="cm-btn" type="button" :disabled="blocked" @click="review = null">返回继续编辑</button>
            </div>
          </section>
        </form>

        <!-- Right: Live Shelf Preview Card + Gallery Studio -->
        <div class="studio-side">
          <section class="cm-panel studio-card">
            <div class="section-head">
              <h2>实时货架预览</h2>
              <span class="cm-badge neutral">随输入即时更新</span>
            </div>
            <div class="live-sku-card">
              <div class="live-sku-visual">
                <img v-if="defaultPreviewImage" :src="catalogMediaUrl(defaultPreviewImage.url)" :alt="defaultPreviewImage.alt" />
                <span v-else class="live-sku-svg" aria-hidden="true" v-html="getSchematicSvg(blueprint)"></span>
              </div>
              <div class="live-sku-meta">
                <span class="cm-badge info">{{ form.brand.trim() || '未填品牌' }}</span>
                <span class="mono muted-small">{{ form.model_code.trim() || '—' }}</span>
              </div>
              <strong class="live-sku-title">{{ form.name.trim() || '未命名商品' }}</strong>
              <p class="live-sku-desc">{{ form.description.trim() || '填写商品概述后，将在此处实时预览货架展示效果。' }}</p>
            </div>
          </section>

          <section id="product-gallery-section" class="cm-panel studio-card">
            <div class="section-head">
              <h2>图库与上传进度</h2>
              <span v-if="skuId" class="cm-badge neutral mono">{{ images.length }} / 12 张</span>
            </div>

            <p v-if="!skuId" class="muted-small">先创建商品，再上传有展示许可的图片；未保存前不会上传文件。</p>
            <p v-else-if="!access.data.value.media_enabled" class="muted-small">图库未开放，请维护者准备图库表、服务器 MinIO 私有桶和专用凭据。</p>

            <template v-else-if="read.data.value">
              <div
                :class="['dropzone', { 'is-dragover': dragOver }]"
                @dragover.prevent="dragOver = true"
                @dragleave="dragOver = false"
                @drop.prevent="dropped"
              >
                <label class="cm-btn cm-btn-sm">
                  <span>选择本地实拍图</span>
                  <input hidden type="file" multiple accept="image/png,image/jpeg,image/webp" :disabled="blocked" @change="picked" />
                </label>
                <span class="muted-small">单张 ≤ 2MiB · PNG / JPEG / WebP · 最多 12 张</span>
              </div>

              <div class="gallery-meta-fields">
                <div class="field">
                  <label for="cm-img-note"><span>图片来源说明 *</span><span v-if="imageNote.trim()" class="field-tick">✓</span></label>
                  <div class="textarea-box">
                    <textarea id="cm-img-note" v-model="imageNote" rows="2" maxlength="1024" :disabled="blocked" placeholder="例如本人拍摄或厂商授权出处" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-img-license"><span>展示许可 *</span><span v-if="imageLicense.trim()" class="field-tick">✓</span></label>
                  <div class="textarea-box">
                    <textarea id="cm-img-license" v-model="imageLicense" rows="2" maxlength="512" :disabled="blocked" placeholder="例如品牌方书面授权电商展示" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-img-url"><span>可选厂商来源 URL</span></label>
                  <div class="input-box">
                    <input id="cm-img-url" v-model="imageSource" type="url" maxlength="2048" :disabled="blocked" placeholder="可留空" />
                  </div>
                </div>
                <label class="checkbox-label">
                  <input v-model="rights" type="checkbox" :disabled="blocked" />
                  <span>我已确认拥有这些图片的展示许可</span>
                </label>
              </div>

              <div v-if="queued.length" class="upload-queue">
                <div v-for="(item, index) in queued" :key="index" class="upload-queue-item">
                  <div class="upload-queue-head">
                    <strong class="mono">{{ item.file.name }}</strong>
                    <span :class="['cm-badge', item.status === '已上传' ? 'success' : item.status === '待核对' ? 'warning' : 'info']">{{ item.status }}</span>
                  </div>
                  <div class="readiness-track">
                    <div
                      :class="['readiness-fill', { 'is-full': queueProgress(item.status).tone === 'green', 'is-warn': queueProgress(item.status).tone === 'warning' }]"
                      :style="{ width: `${queueProgress(item.status).pct}%` }"
                    ></div>
                  </div>
                  <span v-if="item.message" class="muted-small">{{ item.message }}</span>
                </div>
              </div>

              <button
                class="cm-btn cm-btn-primary"
                type="button"
                :disabled="blocked || !rights || !imageNote.trim() || !imageLicense.trim() || !queued.length"
                @click="upload"
              >
                <span v-if="uploading" class="spinner" aria-hidden="true"></span>
                <span>{{ uploading ? '正在逐个上传图片…' : '逐个上传所选图片' }}</span>
              </button>

              <p v-if="!gallery?.images.length" class="muted-small">暂无管理图片，货架仍使用原授权单图或品类示意。</p>

              <div v-if="images.length" class="gallery-grid">
                <article v-for="(image, index) in images" :key="image.id" :class="['gallery-item', { 'is-default': image.id === defaultId }]">
                  <div class="gallery-thumb">
                    <img :src="catalogMediaUrl(image.url)" :alt="image.alt" loading="lazy" />
                  </div>
                  <p class="gallery-note" :title="image.sourceNote">{{ image.sourceNote }}</p>
                  <div class="gallery-item-actions">
                    <span v-if="image.id === defaultId" class="cm-badge info">{{ image.isDefault ? '默认主图' : '待存默认' }}</span>
                    <button v-else type="button" class="cm-btn cm-btn-sm" :disabled="blocked" @click="defaultId = image.id">设为默认</button>
                    <div class="gallery-mini-btns">
                      <button type="button" class="cm-btn cm-btn-sm" :disabled="blocked || index === 0" title="左移" @click="move(index, -1)">←</button>
                      <button type="button" class="cm-btn cm-btn-sm" :disabled="blocked || index === images.length - 1" title="右移" @click="move(index, 1)">→</button>
                      <button
                        v-if="deleting === image.id"
                        type="button"
                        class="cm-btn cm-btn-sm cm-btn-danger"
                        :disabled="blocked"
                        @click="remove"
                      >
                        确认删
                      </button>
                      <button
                        v-else
                        type="button"
                        class="cm-btn cm-btn-sm"
                        :disabled="blocked"
                        @click="deleting = image.id"
                      >
                        删
                      </button>
                    </div>
                  </div>
                </article>
              </div>

              <div v-if="images.length" class="gallery-footer">
                <span class="muted-small" role="status">{{ dirtyGallery ? '检测到顺序或默认图变更，待保存' : '顺序与默认图已同步' }}</span>
                <button class="cm-btn cm-btn-primary cm-btn-sm" type="button" :disabled="blocked || !dirtyGallery" @click="saveGallery">
                  <span v-if="catalogWriting" class="spinner" aria-hidden="true"></span>
                  <span>保存图库顺序</span>
                </button>
              </div>
            </template>
          </section>
        </div>
      </div>

      <CatalogGovernance v-if="!skuId" :blocked="blocked" />
    </template>
  </div>
</template>

<style scoped>
[hidden] { display: none !important; }

.catalog-admin {
  max-width: 1320px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 18px;
}

.view-header {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.cm-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: #2563eb;
  margin-bottom: 4px;
}
.view-header h1 {
  margin: 0;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: #0f172a;
}
.view-header p {
  margin: 4px 0 0;
  font-size: 13px;
  color: #475569;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cm-panel {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 12px;
  box-shadow: none;
}

.cm-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: 6px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  white-space: nowrap;
  cursor: pointer;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease, transform 90ms ease;
}
.cm-btn:hover:not(:disabled) {
  background: #f8fafc;
  border-color: #94a3b8;
}
.cm-btn:active:not(:disabled) {
  transform: scale(0.98);
}
.cm-btn:disabled {
  opacity: 0.48;
  cursor: not-allowed;
}
.cm-btn-primary {
  background: #2563eb;
  border-color: #2563eb;
  color: #ffffff;
  font-weight: 600;
}
.cm-btn-primary:hover:not(:disabled) {
  background: #1d4ed8;
  border-color: #1d4ed8;
}
.cm-btn-danger {
  background: #fef2f2;
  border-color: #fecaca;
  color: #b91c1c;
  font-weight: 600;
}
.cm-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
}

.cm-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 600;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f1f5f9;
  color: #475569;
  white-space: nowrap;
}
.cm-badge.info { background: #eff6ff; color: #1d4ed8; border-color: #bfdbfe; }
.cm-badge.success { background: #f0fdf4; color: #15803d; border-color: #bbf7d0; }
.cm-badge.warning { background: #fffbeb; color: #92400e; border-color: #fde68a; }
.cm-badge.neutral { background: #f1f5f9; color: #475569; }

.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  font-variant-numeric: tabular-nums;
}
.muted-small {
  margin: 0;
  font-size: 12px;
  color: #64748b;
}

/* Workflow Ribbon */
.workflow-ribbon {
  padding: 14px 18px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.wf-steps {
  display: flex;
  align-items: center;
  gap: 10px;
  flex-wrap: wrap;
}
.wf-step {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  font-weight: 600;
  color: #64748b;
}
.wf-step-num {
  width: 22px;
  height: 22px;
  border-radius: 50%;
  display: grid;
  place-items: center;
  font-size: 11px;
  background: #f1f5f9;
  border: 1px solid #cbd5e1;
  color: #475569;
}
.wf-step.is-active { color: #1d4ed8; }
.wf-step.is-active .wf-step-num { background: #2563eb; border-color: #2563eb; color: #ffffff; }
.wf-step.is-done { color: #15803d; }
.wf-step.is-done .wf-step-num { background: #16a34a; border-color: #16a34a; color: #ffffff; }
.wf-arrow { color: #cbd5e1; font-size: 12px; }

.readiness-meter {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 240px;
}
.readiness-label {
  font-size: 12px;
  color: #475569;
  white-space: nowrap;
}
.readiness-track {
  flex: 1;
  height: 6px;
  border-radius: 999px;
  background: #f1f5f9;
  overflow: hidden;
}
.readiness-fill {
  height: 100%;
  border-radius: 999px;
  background: #2563eb;
  transition: width 300ms cubic-bezier(0.16, 1, 0.3, 1), background-color 200ms ease;
}
.readiness-fill.is-full { background: #16a34a; }
.readiness-fill.is-warn { background: #d97706; }

/* Alerts & States */
.state-panel {
  padding: 28px 24px;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
}
.state-panel h2 { margin: 0; font-size: 16px; color: #0f172a; }
.state-panel p { margin: 0; font-size: 13px; color: #64748b; }

.cm-alert {
  margin: 0;
  padding: 12px 16px;
  border-radius: 8px;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.cm-alert p { margin: 2px 0 0; font-size: 12.5px; }
.cm-alert.warning { background: #fffbeb; border: 1px solid #fde68a; border-left: 4px solid #d97706; color: #92400e; }
.cm-alert.danger { background: #fef2f2; border: 1px solid #fecaca; border-left: 4px solid #dc2626; color: #b91c1c; }
.cm-alert.success { background: #f0fdf4; border: 1px solid #bbf7d0; border-left: 4px solid #16a34a; color: #15803d; }

/* Dual Column Studio */
.catalog-studio-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.45fr) minmax(320px, 0.95fr);
  gap: 16px;
  align-items: start;
}
.studio-side {
  display: grid;
  gap: 16px;
}
.studio-card {
  padding: 20px 22px;
  display: grid;
  gap: 16px;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.section-head h2,
.section-head h3 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: #0f172a;
}

.form-fieldset {
  border: 0;
  margin: 0;
  padding: 0;
  display: grid;
  gap: 16px;
}
.form-grid-2 {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px 14px;
}
.field {
  display: grid;
  gap: 5px;
}
.field label {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  font-weight: 600;
  color: #475569;
}
.field-tick {
  font-size: 11px;
  color: #15803d;
  font-weight: 600;
}

.input-box {
  display: flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 11px;
  height: 36px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.input-box input {
  width: 100%;
  min-width: 0;
  border: 0;
  outline: none;
  box-shadow: none;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
}
.input-box input:focus,
.input-box input:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

.textarea-box {
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 9px 11px;
  transition: border-color 150ms ease, box-shadow 150ms ease;
}
.textarea-box:focus-within {
  border-color: #2563eb;
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
}
.textarea-box textarea {
  width: 100%;
  border: 0;
  outline: none;
  box-shadow: none;
  resize: vertical;
  background: transparent;
  font-size: 13px;
  color: #0f172a;
  line-height: 1.55;
}
.textarea-box textarea:focus,
.textarea-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}

/* Blueprint Selector */
.blueprint-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 8px;
}
.blueprint-card {
  padding: 10px 8px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  cursor: pointer;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 6px;
  color: #475569;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.blueprint-card:hover:not(:disabled) {
  border-color: #bfdbfe;
  background: #ffffff;
}
.blueprint-card.is-selected {
  background: #eff6ff;
  border-color: #2563eb;
  color: #1d4ed8;
}
.blueprint-card span:last-child {
  font-size: 12px;
  font-weight: 600;
}
.blueprint-art :deep(svg) {
  width: 28px;
  height: 28px;
}
.blueprint-inline {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 10px 12px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  flex-wrap: wrap;
}
.blueprint-art-sm :deep(svg) {
  width: 34px;
  height: 34px;
  color: #2563eb;
}
.blueprint-inline-text {
  flex: 1;
  min-width: 160px;
  display: grid;
  gap: 2px;
}
.blueprint-inline-text strong { font-size: 13px; color: #0f172a; }
.blueprint-inline-text small { font-size: 11.5px; color: #64748b; }

.form-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 4px;
}

/* Review Diff Box */
.review-box {
  padding: 14px 16px;
  border-radius: 8px;
  background: #eff6ff;
  border: 1px solid #bfdbfe;
  display: grid;
  gap: 12px;
}
.review-box h3 {
  font-size: 13.5px;
  color: #1d4ed8;
}
.review-dl {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 0;
}
.review-dl dt { font-size: 11px; color: #64748b; }
.review-dl dd { margin: 2px 0 0; font-size: 12.5px; font-weight: 600; color: #0f172a; word-break: break-word; }

/* Live Preview Card */
.live-sku-card {
  padding: 16px;
  border-radius: 8px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  gap: 10px;
}
.live-sku-visual {
  height: 124px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: grid;
  place-items: center;
  overflow: hidden;
  color: #2563eb;
}
.live-sku-visual img {
  width: 100%;
  height: 100%;
  object-fit: contain;
}
.live-sku-svg :deep(svg) {
  width: 52px;
  height: 52px;
}
.live-sku-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.live-sku-title {
  font-size: 14.5px;
  color: #0f172a;
}
.live-sku-desc {
  margin: 0;
  font-size: 12px;
  color: #475569;
  line-height: 1.5;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

/* Gallery Studio */
.dropzone {
  padding: 18px 14px;
  border-radius: 8px;
  border: 1.5px dashed #cbd5e1;
  background: #f8fafc;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
  transition: border-color 150ms ease, background-color 150ms ease;
}
.dropzone.is-dragover,
.dropzone:hover {
  border-color: #2563eb;
  background: #eff6ff;
}
.gallery-meta-fields {
  display: grid;
  gap: 10px;
}
.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12.5px;
  color: #0f172a;
  cursor: pointer;
}
.upload-queue {
  display: grid;
  gap: 8px;
}
.upload-queue-item {
  padding: 10px 12px;
  border-radius: 6px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #f8fafc;
  display: grid;
  gap: 6px;
  font-size: 12px;
}
.upload-queue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.gallery-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.gallery-item {
  padding: 10px;
  border-radius: 8px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  background: #ffffff;
  display: grid;
  gap: 8px;
  transition: border-color 140ms ease;
}
.gallery-item.is-default {
  border-color: #2563eb;
  background: #eff6ff;
}
.gallery-thumb {
  height: 80px;
  border-radius: 6px;
  background: #f1f5f9;
  overflow: hidden;
  display: grid;
  place-items: center;
}
.gallery-thumb img {
  width: 100%;
  height: 100%;
  object-fit: cover;
}
.gallery-note {
  margin: 0;
  font-size: 11.5px;
  color: #475569;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.gallery-item-actions {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  flex-wrap: wrap;
}
.gallery-mini-btns {
  display: flex;
  gap: 4px;
}
.gallery-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  flex-wrap: wrap;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
}

@keyframes spin {
  to { transform: rotate(360deg); }
}
.spinner {
  width: 13px;
  height: 13px;
  border-radius: 50%;
  border: 2px solid currentColor;
  border-top-color: transparent;
  animation: spin 0.7s linear infinite;
  display: inline-block;
}

@media (max-width: 1020px) {
  .catalog-studio-grid { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .form-grid-2,
  .blueprint-grid,
  .gallery-grid,
  .review-dl { grid-template-columns: 1fr; }
}
</style>
