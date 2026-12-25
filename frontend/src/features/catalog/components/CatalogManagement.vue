<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { catalogClient, catalogMediaUrl, readGallery } from '../../../services/catalog'
import {
  catalogWriting,
  loadCatalogCommand,
  managementApi,
  pendingCatalogCommand,
  readCatalogAccess,
  recoverCatalogCommand,
  retryCatalogCommand,
  runCatalogCommand,
} from '../../../services/catalog-management'
import { useCatalogRead } from '../useCatalogRead'
import type { CatalogGallery } from '../types'
import { blueprintLabel, blueprintOrder, getSchematicSvg, resolveBlueprintKey } from '../blueprints'
import AppSelect from '../../../components/AppSelect.vue'
import Icon from '../../../components/Icon.vue'
import CatalogGovernance from './CatalogGovernance.vue'
import SpecReview from './SpecReview.vue'
import ManagedProductList from './ManagedProductList.vue'
import KnowledgeManagement from '../../../components/KnowledgeManagement.vue'
import { state } from '../../../platform'

const props = defineProps<{ skuId: string | null }>()
const creating = ref(false)
const section = ref('basic')
const access = useCatalogRead(readCatalogAccess, () => 'catalog-admin-access')
const documents = useCatalogRead(
  signal => catalogClient.documents(props.skuId!, signal),
  () => access.data.value?.can_manage && props.skuId && section.value === 'documents' ? `managed-documents:${props.skuId}` : null,
)
const metadata = useCatalogRead(
  signal => catalogClient.metadata(null, signal),
  () => (access.data.value?.can_manage ? 'admin-categories' : null),
)
const read = useCatalogRead(
  async signal => {
    const detail = await catalogClient.detail(props.skuId!, signal)
    const gallery = access.data.value?.media_enabled
      ? readGallery(await managementApi.getCatalogGallery(props.skuId!, signal))
      : { sku_id: detail.sku_id, catalog_version: detail.catalog_version, images: [] }
    if (detail.catalog_version !== gallery.catalog_version) {
      throw new Error('读取期间目录版本已变化，请重新读取后编辑。')
    }
    return { detail, gallery }
  },
  () => (access.data.value?.can_manage && props.skuId ? props.skuId : null),
)

const empty = () => ({
  name: '',
  brand: '',
  model_code: '',
  series: '',
  variant_label: '',
  description: '',
  source_title: '',
  source_url: '',
  source_note: '',
  category_id: '',
})
const form = ref(empty())
const expectedVersion = ref(0)
const gallery = ref<CatalogGallery | null>(null)
const ordered = ref<string[]>([])
const defaultId = ref('')
const review = ref<Record<string, unknown> | null>(null)
const error = ref('')
const notice = ref('')
const queued = ref<{ file: File; status: string; message: string }[]>([])
const imageNote = ref('')
const imageLicense = ref('')
const imageSource = ref('')
const rights = ref(false)
const uploading = ref(false)
const deleting = ref('')
const galleryStale = ref(false)
const isDragging = ref(false)
let active = true

const blocked = computed(
  () => catalogWriting.value || uploading.value || !!pendingCatalogCommand.value || galleryStale.value,
)
const images = computed(() =>
  ordered.value.flatMap(id => gallery.value?.images.filter(image => image.id === id) ?? []),
)
const remainingSlots = computed(() => Math.max(0, 12 - images.value.length))
const blueprint = computed(() =>
  form.value.category_id
    ? resolveBlueprintKey(
        form.value.category_id,
        metadata.data.value?.items.find(item => item.id === form.value.category_id)?.name ?? '',
      )
    : null,
)
const categoryOptions = computed(
  () => metadata.data.value?.items.map(category => ({ value: category.id, label: category.name })) ?? [],
)
const blueprintChoices = computed(() =>
  [...(metadata.data.value?.items ?? [])]
    .sort((first, second) => blueprintOrder(first.id) - blueprintOrder(second.id))
    .map(category => {
      const id = resolveBlueprintKey(category.id, category.name)
      return { category, id, label: blueprintLabel(id) }
    }),
)
const currentCategory = computed(() =>
  metadata.data.value?.items.find(item => item.id === form.value.category_id),
)
const currentBlueprintLabel = computed(() => blueprintLabel(blueprint.value))
const blueprintNotice = ref('')

const reviewFieldLabels: Record<string, string> = {
  name: '名称',
  brand: '品牌',
  model_code: '型号',
  series: '系列',
  variant_label: '型号说明',
  description: '基本说明',
  source_title: '资料标题',
  source_url: '厂商链接',
  source_note: '来源说明',
  category_id: '类目',
  expected_version: '基准版本',
}

function formatFileSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`
}

function selectBlueprint(categoryId: string, label: string) {
  if (
    props.skuId ||
    blocked.value ||
    review.value ||
    !metadata.data.value?.items.some(category => category.id === categoryId)
  ) {
    return
  }
  form.value.category_id = categoryId
  blueprintNotice.value = `已切换至${label}品类，蓝图仅作为无实拍图时的默认外观。`
}

async function focusGallery() {
  section.value = 'gallery'
  await nextTick()
  document.getElementById('product-gallery-section')?.scrollIntoView({ behavior: 'smooth', block: 'start' })
}

const dirtyGallery = computed(
  () =>
    gallery.value &&
    (defaultId.value !== gallery.value.images.find(image => image.isDefault)?.id ||
      ordered.value.join(',') !== gallery.value.images.map(image => image.id).join(',')),
)

watch(
  () => read.data.value,
  value => {
    if (!value) return
    const item = value.detail
    form.value = {
      name: item.name,
      brand: item.brand,
      model_code: item.model_code,
      series: item.series ?? '',
      variant_label: item.variant_label ?? '',
      description: item.description,
      source_title: item.source_title,
      source_url: item.source_url ?? '',
      source_note: item.source_note,
      category_id: item.category_id,
    }
    expectedVersion.value = item.catalog_version
    setGallery(value.gallery)
    review.value = null
  },
)

watch(
  () => props.skuId,
  () => {
    form.value = empty()
    review.value = null
    gallery.value = null
    queued.value = []
    error.value = ''
    notice.value = ''
    blueprintNotice.value = ''
    deleting.value = ''
  },
)

function setGallery(value: CatalogGallery) {
  gallery.value = value
  galleryStale.value = false
  expectedVersion.value = value.catalog_version
  ordered.value = value.images.map(image => image.id)
  defaultId.value = value.images.find(image => image.isDefault)?.id ?? ''
}

async function refreshGallery() {
  if (!props.skuId) return
  galleryStale.value = true
  try {
    const value = readGallery(await managementApi.getCatalogGallery(props.skuId))
    if (active) setGallery(value)
  } catch (failure) {
    if (active) {
      error.value =
        failure instanceof Error ? failure.message : '图库展示刷新失败，已确认的写入不会重新发送。'
    }
    throw failure
  }
}

function failedImage(event: Event) {
  if (event.target instanceof HTMLImageElement) event.target.classList.add('failed')
}

function prepare() {
  error.value = ''
  const { category_id, ...fields } = form.value
  review.value = {
    ...fields,
    series: fields.series || null,
    variant_label: fields.variant_label || null,
    source_url: fields.source_url || null,
    ...(props.skuId ? { expected_version: expectedVersion.value } : { category_id }),
  }
}

async function saved(value: { sku_id: string; catalog_version: number }) {
  notice.value = `服务器已确认目录版本 ${value.catalog_version}；未写入订单或知识库。`
  review.value = null
  if (props.skuId !== value.sku_id) {
    state.notice = '商品已创建。可继续完善信息、上传关联资料或查看前台。'
    window.location.hash = `/catalog/manage?sku_id=${encodeURIComponent(value.sku_id)}`
  } else {
    await read.refresh()
  }
}

async function save() {
  if (!review.value || blocked.value) return
  const payload = { ...review.value }
  const identifier = props.skuId
  error.value = ''
  try {
    await saved(
      await runCatalogCommand(identifier ? 'update' : 'create', payload, input =>
        identifier ? managementApi.updateCatalogProduct(identifier, input) : managementApi.createCatalogProduct(input),
      ),
    )
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '管理请求未完成，请核对。'
  }
}

function files(values: FileList | File[]) {
  error.value = ''
  if (blocked.value) return
  const list = Array.from(values)
  if (
    list.length + (gallery.value?.images.length ?? 0) > 12 ||
    list.some(
      file =>
        file.size > 2 * 1024 * 1024 ||
        !['image/png', 'image/jpeg', 'image/webp'].includes(file.type),
    )
  ) {
    error.value = '每张图片最多2MiB，仅PNG/JPEG/WebP，图库合计最多12张。'
    return
  }
  queued.value = list.map(file => ({ file, status: '待上传', message: '' }))
}

function picked(event: Event) {
  if (event.target instanceof HTMLInputElement && event.target.files) {
    files(event.target.files)
    event.target.value = ''
  }
}

function dropped(event: DragEvent) {
  isDragging.value = false
  if (event.dataTransfer?.files) files(event.dataTransfer.files)
}

function removeQueued(index: number) {
  if (blocked.value) return
  const target = queued.value[index]
  if (!target || target.status !== '待上传') return
  queued.value.splice(index, 1)
}

async function upload() {
  if (
    !props.skuId ||
    blocked.value ||
    !queued.value.length ||
    !rights.value ||
    !imageNote.value.trim() ||
    !imageLicense.value.trim()
  ) {
    return
  }
  const id = props.skuId
  const source = {
    source_url: imageSource.value || null,
    source_note: imageNote.value,
    license: imageLicense.value,
  }
  uploading.value = true
  error.value = ''
  notice.value = ''
  try {
    for (const item of queued.value) {
      if (!active) break
      if (item.status === '已上传') continue
      item.status = '上传中'
      try {
        const result = await runCatalogCommand(
          'upload',
          { ...source, expected_version: expectedVersion.value, alt: form.value.name.slice(0, 230) + ' 商品图片' },
          input => managementApi.uploadCatalogImage(id, item.file, input),
        )
        item.status = '已上传'
        expectedVersion.value = result.catalog_version
        if (!active) break
        await refreshGallery()
      } catch (failure) {
        if (item.status !== '已上传') item.status = '待核对'
        item.message = failure instanceof Error ? failure.message : '上传未确认。'
        throw failure
      }
    }
    if (active) {
      notice.value = '本批已确认图片处理完毕，请核对默认图与顺序；尚未确认的项目不会自动重试。'
    }
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '上传已暂停。'
  } finally {
    uploading.value = false
  }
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
    await runCatalogCommand(
      'gallery',
      {
        expected_version: expectedVersion.value,
        ordered_image_ids: [...ordered.value],
        default_image_id: defaultId.value,
      },
      input => managementApi.updateCatalogGallery(id, input),
    )
    notice.value = '服务器已确认图片顺序与默认预览。'
    await refreshGallery()
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '图库变更未确认。'
  }
}

async function remove() {
  if (!props.skuId || !deleting.value || blocked.value) return
  const id = props.skuId
  const imageId = deleting.value
  error.value = ''
  try {
    await runCatalogCommand(
      'delete-image',
      { expected_version: expectedVersion.value },
      input => managementApi.deleteCatalogImage(id, imageId, input),
    )
    deleting.value = ''
    notice.value = '服务器已移除此图片关联，原图片读取入口失效。'
    await refreshGallery()
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '删除未确认。'
  }
}

async function recover(retry = false) {
  error.value = ''
  try {
    const result = await (retry ? retryCatalogCommand() : recoverCatalogCommand())
    queued.value = []
    await saved(result)
  } catch (failure) {
    error.value = failure instanceof Error ? failure.message : '原请求状态暂不可确认。'
  }
}

onMounted(loadCatalogCommand)
onBeforeUnmount(() => {
  active = false
})
</script>

<template>
  <div class="catalog-admin" @error.capture="failedImage">
    <section v-if="access.loading.value" class="cm-panel state-panel" role="status" aria-live="polite">
      <div class="skeleton-bar w-sm" aria-hidden="true"></div>
      <div class="skeleton-bar w-md" aria-hidden="true"></div>
      <h2>正在读取管理权限…</h2>
      <p>正在校验当前身份的商品目录管理权限。</p>
    </section>

    <section v-else-if="access.error.value || !access.data.value?.can_manage" class="cm-panel state-panel">
      <span class="cm-badge neutral">权限受限</span>
      <h2>商品管理未开放或没有权限</h2>
      <p>普通选型用户不显示商品写入入口。页面不以本地开关替代服务端权限。</p>
      <div class="inline-actions">
        <button type="button" class="cm-btn" @click="access.refresh">重新读取权限</button>
        <a class="cm-btn cm-btn-primary" href="#/catalog">
          <Icon name="arrow-left" :size="14" />
          <span>返回目录</span>
        </a>
      </div>
    </section>

    <template v-else>
      <header class="view-header">
        <div class="header-main">
          <div class="eyebrow-row">
            <span class="cm-eyebrow">
              <Icon name="layout-dashboard" :size="13" />
              <span>管理中心 → 商品管理</span>
            </span>
            <span :class="['cm-badge', skuId ? 'info' : 'neutral']">
              {{ skuId ? '维护当前商品' : creating ? '新建商品' : '商品列表' }}
            </span>
          </div>
          <h1>{{ skuId ? (read.data.value?.detail.name ?? '维护商品') : creating ? '新建商品' : '商品管理' }}</h1>
          <p>{{ skuId ? '完善信息后上传关联资料，发布结果可从商品前台核对。' : '选择一个商品进行维护，或创建新的目录商品。' }}</p>
        </div>

        <div class="header-actions">
          <button v-if="skuId" type="button" class="cm-btn" @click="section = 'documents'">上传资料</button>
          <a
            v-if="skuId"
            class="cm-btn"
            :href="`#/catalog/sku/${encodeURIComponent(skuId)}`"
          >
            <span>查看前台</span>
            <Icon name="chevron-right" :size="14" />
          </a>
          <a v-if="skuId" class="cm-btn" href="#/catalog/manage">
            <Icon name="arrow-left" :size="14" />
            <span>返回商品管理</span>
          </a>
          <a v-else class="cm-btn" href="#/catalog">
            <Icon name="arrow-left" :size="14" />
            <span>返回商品目录</span>
          </a>
        </div>
      </header>

      <ManagedProductList v-if="!skuId && !creating" @create="creating = true" />
      <template v-if="skuId || creating">
      <button v-if="creating && !skuId" class="text-button" type="button" :disabled="blocked" @click="creating = false">返回商品列表</button>
      <nav v-if="skuId" class="maintenance-sections" aria-label="商品维护区域"><button v-for="item in [{id: 'basic', label: '基础信息'}, {id: 'specs', label: '规格与证据'}, {id: 'gallery', label: '商品图库'}, {id: 'documents', label: '关联资料'}]" :key="item.id" type="button" class="button secondary" :aria-pressed="section === item.id" @click="section = item.id">{{ item.label }}</button></nav>
      <SpecReview v-if="read.data.value" v-show="section === 'specs'" :detail="read.data.value.detail" :blocked="blocked" @saved="saved" />
      <section v-if="skuId" v-show="section === 'documents'" class="cm-panel section-card">
        <h2>关联资料</h2>
        <p>资料发布后请刷新核对关联。上传文档中的图示不会替代商品封面。</p>
        <button type="button" class="cm-btn" :disabled="documents.loading.value" @click="documents.refresh()">刷新关联资料</button>
        <p v-if="documents.loading.value" role="status">正在读取商品关联资料…</p>
        <p v-if="documents.error.value" role="alert">{{ documents.error.value.message }}</p>
        <ul v-if="documents.data.value?.length">
          <li v-for="item in documents.data.value" :key="item.id"><a :href="`#/knowledge/documents/${encodeURIComponent(item.id)}`">{{ item.title }}</a> · {{ item.confirmed ? '关联已确认' : '关联待核对' }}</li>
        </ul>
        <p v-else-if="documents.data.value">当前未取得已关联资料，可从下方上传。</p>
        <KnowledgeManagement :key="skuId" :linked-sku-id="skuId" upload-only />
      </section>

      <section v-if="pendingCatalogCommand" class="cm-alert warning" role="status">
        <div class="alert-body">
          <strong>原管理请求回执待核对</strong>
          <p>请先读取原请求或使用当前页面保留的原请求重试，不会自动创建另一笔。</p>
        </div>
        <div class="inline-actions">
          <button class="cm-btn cm-btn-sm" type="button" :disabled="catalogWriting" @click="recover()">
            读取原请求回执
          </button>
          <button class="cm-btn cm-btn-sm" type="button" :disabled="catalogWriting" @click="recover(true)">
            使用原请求重试
          </button>
        </div>
      </section>

      <div v-if="error" class="cm-alert danger" role="alert">
        <p>{{ error }}</p>
        <button type="button" class="alert-close" aria-label="关闭错误提示" @click="error = ''">
          <Icon name="x" :size="14" />
        </button>
      </div>

      <div v-if="notice" class="cm-alert success" role="status">
        <p>{{ notice }}</p>
        <button type="button" class="alert-close" aria-label="关闭状态提示" @click="notice = ''">
          <Icon name="x" :size="14" />
        </button>
      </div>

      <section v-if="galleryStale" class="cm-alert warning" role="status">
        <p>写入回执已确认，但图库展示尚未刷新。请先读取最新图库，不要重复上传。</p>
        <button
          type="button"
          class="cm-btn cm-btn-sm"
          :disabled="catalogWriting || uploading"
          @click="refreshGallery().catch(() => {})"
        >
          重新读取图库
        </button>
      </section>

      <section v-if="read.loading.value || metadata.loading.value" class="cm-panel state-panel" role="status">
        <div class="skeleton-bar w-md" aria-hidden="true"></div>
        <div class="skeleton-bar w-lg" aria-hidden="true"></div>
        <p>正在读取当前目录和版本…</p>
      </section>

      <section v-if="read.error.value || metadata.error.value" class="cm-alert danger" role="alert">
        <p>{{ read.error.value?.message ?? metadata.error.value?.message }}</p>
        <button
          class="cm-btn cm-btn-sm"
          type="button"
          :disabled="blocked"
          @click="read.refresh(); metadata.refresh()"
        >
          重新读取，不覆盖服务器
        </button>
      </section>

      <div class="admin-layout">
        <section id="product-gallery-section" v-show="section === 'gallery'" class="cm-panel section-card gallery-panel">
          <div class="section-head">
            <div class="section-title-group">
              <h2>商品图库</h2>
              <span v-if="skuId && access.data.value.media_enabled" class="muted-small">
                还可上传 {{ remainingSlots }} 张
              </span>
            </div>
            <span v-if="skuId" class="cm-badge neutral mono">{{ images.length }} / 12 张</span>
          </div>

          <div v-if="!skuId" class="empty-hint-box">
            <p class="muted-small">先创建商品，再上传有展示许可的图片；未保存前不会上传文件。</p>
          </div>
          <div v-else-if="!access.data.value.media_enabled" class="empty-hint-box">
            <p class="muted-small">图库未开放，请维护者准备图库表、服务器 MinIO 私有桶和专用凭据。</p>
          </div>

          <template v-else-if="read.data.value">
            <p class="muted-small">最多 12 张，每张 ≤ 2MiB（PNG / JPEG / WebP）。处理并移除 EXIF 后存入私有桶。</p>

            <div
              :class="['upload-dropzone', { 'is-dragging': isDragging, 'is-disabled': blocked }]"
              @dragenter.prevent="isDragging = !blocked"
              @dragover.prevent="isDragging = !blocked"
              @dragleave="isDragging = false"
              @drop.prevent="dropped"
            >
              <div class="dropzone-icon" aria-hidden="true">
                <Icon name="paperclip" :size="18" />
              </div>
              <label class="cm-btn cm-btn-sm dropzone-trigger">
                <span>选择本地实拍图</span>
                <input
                  hidden
                  type="file"
                  multiple
                  accept="image/png,image/jpeg,image/webp"
                  :disabled="blocked"
                  @change="picked"
                />
              </label>
              <p>PNG / JPEG / WebP · 拖拽至此或点击多选</p>
            </div>

            <div class="admin-form-grid">
              <div class="field full-span">
                <label for="cm-img-note">图片来源说明 <span class="req">*</span></label>
                <div class="input-box">
                  <textarea
                    id="cm-img-note"
                    v-model="imageNote"
                    rows="2"
                    maxlength="1024"
                    :disabled="blocked"
                    placeholder="例如本人拍摄或厂商授权出处"
                  />
                </div>
              </div>
              <div class="field full-span">
                <label for="cm-img-license">展示许可 <span class="req">*</span></label>
                <div class="input-box">
                  <textarea
                    id="cm-img-license"
                    v-model="imageLicense"
                    rows="2"
                    maxlength="512"
                    :disabled="blocked"
                    placeholder="例如品牌方书面授权电商展示"
                  />
                </div>
              </div>
              <div class="field full-span">
                <label for="cm-img-url">可选厂商来源 URL</label>
                <div class="input-box">
                  <input
                    id="cm-img-url"
                    v-model="imageSource"
                    type="url"
                    maxlength="2048"
                    :disabled="blocked"
                    placeholder="可留空"
                  />
                </div>
              </div>
              <div class="field full-span">
                <label class="checkbox-label">
                  <input v-model="rights" type="checkbox" :disabled="blocked" />
                  <span>我已确认拥有这些图片的展示许可</span>
                </label>
              </div>
            </div>

            <ul v-if="queued.length" class="queued-list">
              <li v-for="(item, index) in queued" :key="index">
                <div class="queued-file-meta">
                  <span class="queued-name">{{ item.file.name }}</span>
                  <span class="muted-small mono">{{ formatFileSize(item.file.size) }}</span>
                </div>
                <div class="queued-file-status">
                  <span
                    :class="[
                      'cm-badge',
                      item.status === '已上传'
                        ? 'success'
                        : item.status === '待核对'
                          ? 'warning'
                          : item.status === '上传中'
                            ? 'info'
                            : 'neutral',
                    ]"
                  >
                    {{ item.status }}
                  </span>
                  <button
                    v-if="item.status === '待上传'"
                    type="button"
                    class="queued-remove-btn"
                    :disabled="blocked"
                    aria-label="移出待上传队列"
                    @click="removeQueued(index)"
                  >
                    <Icon name="x" :size="12" />
                  </button>
                </div>
                <span v-if="item.message" class="queued-msg">{{ item.message }}</span>
              </li>
            </ul>

            <button
              class="cm-btn cm-btn-primary upload-submit-btn"
              type="button"
              :disabled="blocked || !rights || !imageNote.trim() || !imageLicense.trim() || !queued.length"
              @click="upload"
            >
              {{ uploading ? '正在逐个上传…' : `逐个上传所选图片${queued.length ? ` (${queued.length})` : ''}` }}
            </button>

            <div v-if="!gallery?.images.length" class="empty-hint-box">
              <p class="muted-small">暂无管理图片，货架仍使用原授权单图或品类示意。</p>
            </div>

            <div v-if="images.length" class="admin-img-grid">
              <article
                v-for="(image, index) in images"
                :key="image.id"
                :class="['admin-img-card', { 'is-default': image.id === defaultId }]"
              >
                <div class="img-thumb-box">
                  <img :src="catalogMediaUrl(image.url)" :alt="image.alt" width="84" height="64" loading="lazy" />
                  <span class="img-order-pill mono">#{{ index + 1 }}</span>
                  <span v-if="image.id === defaultId" class="default-tag">
                    {{ image.isDefault ? '默认' : '待存' }}
                  </span>
                </div>
                <div class="img-card-body">
                  <p>{{ image.sourceNote }}</p>
                  <label class="checkbox-label">
                    <input
                      v-model="defaultId"
                      type="radio"
                      :value="image.id"
                      name="catalog-default-image"
                      :disabled="blocked"
                    />
                    <span>{{ image.isDefault ? '当前默认预览' : '设为默认（待保存）' }}</span>
                  </label>
                  <div class="img-card-actions">
                    <button
                      type="button"
                      class="cm-btn cm-btn-text"
                      :disabled="blocked || index === 0"
                      @click="move(index, -1)"
                    >
                      上移
                    </button>
                    <button
                      type="button"
                      class="cm-btn cm-btn-text"
                      :disabled="blocked || index === images.length - 1"
                      @click="move(index, 1)"
                    >
                      下移
                    </button>
                    <button
                      type="button"
                      class="cm-btn cm-btn-text cm-btn-danger-text"
                      :disabled="blocked"
                      @click="deleting = image.id"
                    >
                      移除图片
                    </button>
                  </div>
                </div>
              </article>
            </div>

            <div v-if="images.length" class="gallery-footer">
              <span :class="['muted-small', { 'dirty-hint': dirtyGallery }]" role="status">
                {{ dirtyGallery ? '默认图或顺序尚未保存，货架仍以服务器为准' : '当前顺序与服务器一致' }}
              </span>
              <button
                class="cm-btn cm-btn-primary cm-btn-sm"
                type="button"
                :disabled="blocked || !dirtyGallery"
                @click="saveGallery"
              >
                保存顺序与默认预览
              </button>
            </div>

            <section v-if="deleting" class="cm-alert warning">
              <div class="alert-body">
                <strong>确认移除此图片？</strong>
                <p>从图库移除后，该图片入口失效；删除默认图时使用剩余第一张。</p>
              </div>
              <div class="inline-actions">
                <button type="button" class="cm-btn cm-btn-sm cm-btn-danger" :disabled="blocked" @click="remove">
                  确认移除
                </button>
                <button type="button" class="cm-btn cm-btn-text" :disabled="blocked" @click="deleting = ''">
                  取消
                </button>
              </div>
            </section>
          </template>
        </section>

        <form
          v-if="metadata.data.value && (!skuId || read.data.value)"
          v-show="section === 'basic'"
          class="cm-panel section-card admin-product-form"
          @submit.prevent="prepare"
        >
          <div class="section-head">
            <h2>商品基本资料</h2>
            <details v-if="skuId"><summary>诊断详情</summary><p>当前目录版本：{{ expectedVersion }}。保存仍使用版本冲突保护。</p></details>
            <span v-else>在现有类目中创建独立商品</span>
          </div>

          <fieldset class="form-fieldset" :disabled="blocked || !!review">
            <div class="form-section">
              <div class="form-section-head">
                <span class="step-index mono">01</span>
                <h3>基础标识</h3>
              </div>
              <div class="admin-form-grid">
                <div class="field">
                  <span>细分类目 <span class="req">*</span></span>
                  <AppSelect
                    v-model="form.category_id"
                    :options="categoryOptions"
                    :disabled="!!skuId || blocked || !!review"
                    required
                    aria-label="细分类目"
                    placeholder="选择已登记类目"
                  />
                </div>
                <div class="field">
                  <label for="cm-name">名称 <span class="req">*</span></label>
                  <div class="input-box">
                    <input id="cm-name" v-model="form.name" required maxlength="255" placeholder="完整商品名称" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-brand">品牌 <span class="req">*</span></label>
                  <div class="input-box">
                    <input id="cm-brand" v-model="form.brand" required maxlength="128" placeholder="品牌官方名称" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-model">型号 <span class="req">*</span></label>
                  <div class="input-box">
                    <input id="cm-model" v-model="form.model_code" required maxlength="191" placeholder="厂商型号编码" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-series">系列</label>
                  <div class="input-box">
                    <input id="cm-series" v-model="form.series" maxlength="128" placeholder="可选产品系列" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-variant">型号说明</label>
                  <div class="input-box">
                    <input id="cm-variant" v-model="form.variant_label" maxlength="128" placeholder="如规格档位或接口版本" />
                  </div>
                </div>
              </div>
            </div>

            <div class="form-section">
              <div class="form-section-head">
                <span class="step-index mono">02</span>
                <h3>厂商出处与说明</h3>
              </div>
              <div class="admin-form-grid">
                <div class="field">
                  <label for="cm-src-title">资料标题 <span class="req">*</span></label>
                  <div class="input-box">
                    <input id="cm-src-title" v-model="form.source_title" required maxlength="255" placeholder="厂商规格书或官网页面标题" />
                  </div>
                </div>
                <div class="field">
                  <label for="cm-src-url">厂商来源 URL</label>
                  <div class="input-box">
                    <input
                      id="cm-src-url"
                      v-model="form.source_url"
                      type="url"
                      maxlength="2048"
                      placeholder="可留空；仅允许厂商 HTTPS 域名"
                    />
                  </div>
                </div>
                <div class="field full-span">
                  <label for="cm-desc">基本说明</label>
                  <div class="input-box">
                    <textarea id="cm-desc" v-model="form.description" maxlength="8000" rows="3" placeholder="客观概述适用场景与形态特征" />
                  </div>
                </div>
                <div class="field full-span">
                  <label for="cm-src-note">来源说明 <span class="req">*</span></label>
                  <div class="input-box">
                    <textarea id="cm-src-note" v-model="form.source_note" required maxlength="8000" rows="3" placeholder="注明厂商资料版本、核验日期或页码出处" />
                  </div>
                </div>
              </div>
            </div>

            <div class="form-section">
              <div class="form-section-head">
                <span class="step-index mono">03</span>
                <h3>默认外观蓝图</h3>
              </div>
              <template v-if="!skuId">
                <p class="muted-small">点击下方品类蓝图可切换对应类目；无商品图时自动作为默认外观，不写入技术规格。</p>
                <p v-if="blueprintNotice" class="cm-badge info" role="status">{{ blueprintNotice }}</p>
                <div class="blueprint-picker" role="group" aria-label="选择商品类目和默认外观蓝图">
                  <button
                    v-for="choice in blueprintChoices"
                    :key="choice.category.id"
                    type="button"
                    :class="['blueprint-opt', { 'is-selected': form.category_id === choice.category.id }]"
                    :aria-pressed="form.category_id === choice.category.id"
                    :disabled="blocked || !!review"
                    @click="selectBlueprint(choice.category.id, choice.category.name)"
                  >
                    <span class="blueprint-opt-art" aria-hidden="true" v-html="getSchematicSvg(choice.id)"></span>
                    <strong>
                      <span>{{ choice.category.name }}</span>
                      <span v-if="form.category_id === choice.category.id" class="bp-check" aria-hidden="true">
                        <Icon name="check" :size="13" />
                      </span>
                    </strong>
                    <small>{{ choice.label }}蓝图 · 品类示意</small>
                  </button>
                </div>
                <p v-if="!blueprintChoices.length" class="muted-small">
                  类目尚不可读，请使用上方重新读取入口，不提供虚构类目。
                </p>
              </template>
              <article v-else class="blueprint-preview">
                <span class="blueprint-preview-art" aria-hidden="true" v-html="getSchematicSvg(blueprint)"></span>
                <div class="blueprint-preview-body">
                  <strong>{{ currentCategory?.name ?? '当前类目' }}</strong>
                  <p>当前蓝图：{{ currentBlueprintLabel }}。无商品图时显示品类示意，不代表实物，不写入技术规格。</p>
                  <button type="button" class="cm-btn cm-btn-sm" @click="focusGallery">前往上传实拍图</button>
                </div>
              </article>
            </div>

            <div class="form-footer">
              <span class="muted-small">技术参数未登记时保持未知，不根据名称自动补齐。</span>
              <button class="cm-btn cm-btn-primary" type="submit">核对保存内容</button>
            </div>
          </fieldset>

          <section v-if="review" class="review-box" aria-live="polite">
            <div class="review-head">
              <Icon name="file-text" :size="16" />
              <h3>确认目录变更（提交前核对）</h3>
            </div>
            <dl class="review-dl">
              <div v-for="(value, field) in review" :key="field" class="review-item">
                <dt>{{ reviewFieldLabels[field] ?? '目录字段' }}</dt>
                <dd>{{ value ?? '未填写' }}</dd>
              </div>
            </dl>
            <div class="inline-actions">
              <button class="cm-btn cm-btn-primary" type="button" :disabled="blocked" @click="save">
                <Icon name="check" :size="14" />
                <span>{{ catalogWriting ? '正在保存…' : '确认保存到目录' }}</span>
              </button>
              <button class="cm-btn" type="button" :disabled="blocked" @click="review = null">返回修改</button>
            </div>
          </section>
        </form>
      </div>
      </template>
      <details v-if="!skuId && !creating"><summary>资料与规格待核对项</summary><CatalogGovernance :blocked="blocked" /></details>
    </template>
  </div>
</template>

<style scoped>
.catalog-admin {
  max-width: 1280px;
  width: 100%;
  margin: 0 auto;
  display: grid;
  gap: 16px;
}
.maintenance-sections { display: flex; flex-wrap: wrap; gap: 8px; }
.maintenance-sections button[aria-pressed="true"] { color: var(--color-primary); border-color: var(--color-primary); background: var(--color-selected); }

.cm-panel {
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-panel, 12px);
}

.cm-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 6px;
  height: 34px;
  padding: 0 13px;
  border-radius: var(--radius-control, 8px);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  background: var(--color-surface, #ffffff);
  color: var(--color-text, #0f172a);
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease, color 140ms ease;
}
.cm-btn:hover:not(:disabled) {
  background: var(--color-surface-subtle, #f1f5f9);
  border-color: #94a3b8;
}
.cm-btn-primary {
  background: var(--color-primary, #2563eb);
  border-color: var(--color-primary, #2563eb);
  color: var(--color-on-primary, #ffffff);
  font-weight: 600;
}
.cm-btn-primary:hover:not(:disabled) {
  background: var(--color-primary-hover, #1d4ed8);
  border-color: var(--color-primary-hover, #1d4ed8);
}
.cm-btn-danger {
  background: var(--color-danger, #dc2626);
  border-color: var(--color-danger, #dc2626);
  color: #ffffff;
  font-weight: 600;
}
.cm-btn-danger:hover:not(:disabled) {
  background: #b91c1c;
  border-color: #b91c1c;
}
.cm-btn-sm {
  height: 29px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: var(--radius-chip, 6px);
}
.cm-btn-text {
  border-color: transparent;
  background: transparent;
  color: var(--color-primary, #2563eb);
  padding: 0 7px;
  height: 26px;
  font-size: 12px;
}
.cm-btn-text:hover:not(:disabled) {
  background: var(--color-selected, #eff6ff);
}
.cm-btn-danger-text {
  color: var(--color-danger, #dc2626);
}
.cm-btn-danger-text:hover:not(:disabled) {
  background: var(--color-danger-bg, #fef2f2);
}
.cm-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.cm-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 9px;
  border-radius: var(--radius-pill, 999px);
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.45;
  border: 1px solid transparent;
  white-space: nowrap;
}
.cm-badge.info {
  background: var(--color-info-bg, #eff6ff);
  color: var(--color-info, #2563eb);
  border-color: var(--color-info-border, #bfdbfe);
}
.cm-badge.success {
  background: var(--color-success-bg, #ecfdf5);
  color: var(--color-success, #047857);
  border-color: var(--color-success-border, #a7f3d0);
}
.cm-badge.warning {
  background: var(--color-warning-bg, #fffbeb);
  color: var(--color-warning, #b45309);
  border-color: var(--color-warning-border, #fde68a);
}
.cm-badge.neutral {
  background: var(--color-surface-subtle, #f1f5f9);
  color: var(--color-secondary, #475569);
  border-color: var(--color-border, rgba(15, 23, 42, 0.09));
}

.view-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.header-main {
  min-width: 0;
}
.eyebrow-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.cm-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 11.5px;
  font-weight: 700;
  color: var(--color-primary, #2563eb);
  letter-spacing: 0.04em;
}
.view-header h1 {
  margin: 5px 0 4px;
  font-size: 22px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--color-text, #0f172a);
}
.view-header p {
  margin: 0;
  font-size: 13.5px;
  color: var(--color-secondary, #475569);
}
.header-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}

.cm-alert {
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--radius-card, 8px);
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.cm-alert p {
  margin: 2px 0 0;
  line-height: 1.5;
}
.alert-body {
  min-width: 0;
  flex: 1 1 240px;
}
.alert-close {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  border-radius: 6px;
  border: 0;
  background: transparent;
  color: inherit;
  cursor: pointer;
  opacity: 0.7;
  flex-shrink: 0;
  transition: opacity 140ms ease, background-color 140ms ease;
}
.alert-close:hover {
  opacity: 1;
  background: rgba(15, 23, 42, 0.06);
}
.cm-alert.danger {
  background: var(--color-danger-bg, #fef2f2);
  border: 1px solid var(--color-danger-border, #fecaca);
  border-left: 4px solid var(--color-danger, #dc2626);
  color: #b91c1c;
}
.cm-alert.warning {
  background: var(--color-warning-bg, #fffbeb);
  border: 1px solid var(--color-warning-border, #fde68a);
  border-left: 4px solid #d97706;
  color: #92400e;
}
.cm-alert.success {
  background: var(--color-success-bg, #ecfdf5);
  border: 1px solid var(--color-success-border, #a7f3d0);
  border-left: 4px solid var(--color-success, #047857);
  color: var(--color-success, #047857);
}

.section-card {
  padding: 20px 22px;
  display: grid;
  gap: 14px;
  min-width: 0;
}
.section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.section-title-group {
  display: flex;
  align-items: baseline;
  gap: 10px;
  flex-wrap: wrap;
}
.section-head h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
}

.admin-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.empty-hint-box {
  padding: 14px 16px;
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  border: 1px dashed var(--color-border-strong, #cbd5e1);
}

.form-fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 18px;
  min-width: 0;
}
.form-section {
  display: grid;
  gap: 12px;
  padding-top: 16px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.form-section:first-of-type {
  padding-top: 0;
  border-top: 0;
}
.form-section-head {
  display: flex;
  align-items: center;
  gap: 8px;
}
.step-index {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 20px;
  padding: 0 6px;
  border-radius: 5px;
  background: var(--color-selected, #eff6ff);
  color: var(--color-primary, #2563eb);
  font-size: 11px;
  font-weight: 700;
}
.form-section h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--color-text, #0f172a);
}

.admin-form-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.field {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.field.full-span {
  grid-column: 1 / -1;
}
.field label,
.field > span {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--color-secondary, #475569);
}
.req {
  color: var(--color-danger, #dc2626);
}

.input-box {
  display: flex;
  align-items: center;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-control, 8px);
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: var(--color-primary, #2563eb);
  box-shadow: 0 0 0 3px rgba(37, 99, 235, 0.12);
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
  color: var(--color-text, #0f172a);
  padding: 8px 0;
}
.input-box input::placeholder,
.input-box textarea::placeholder {
  color: #94a3b8;
}
.input-box input:focus,
.input-box input:focus-visible,
.input-box textarea:focus,
.input-box textarea:focus-visible {
  border: 0;
  outline: none;
  box-shadow: none;
}
.input-box textarea {
  resize: vertical;
  line-height: 1.5;
}

.upload-dropzone {
  border: 1.5px dashed var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  padding: 18px 14px;
  text-align: center;
  display: grid;
  gap: 8px;
  justify-items: center;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.upload-dropzone.is-dragging {
  border-color: var(--color-primary, #2563eb);
  background: var(--color-selected, #eff6ff);
}
.upload-dropzone.is-disabled {
  opacity: 0.6;
}
.dropzone-icon {
  width: 34px;
  height: 34px;
  border-radius: 999px;
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  color: var(--color-primary, #2563eb);
  display: grid;
  place-items: center;
}
.upload-dropzone p {
  margin: 0;
  font-size: 12px;
  color: var(--color-muted, #64748b);
}
.dropzone-trigger {
  cursor: pointer;
}

.queued-list {
  margin: 0;
  padding: 0;
  list-style: none;
  display: grid;
  gap: 6px;
  font-size: 12.5px;
}
.queued-list li {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: 4px 8px;
  padding: 8px 10px;
  background: var(--color-canvas, #f8fafc);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-chip, 6px);
}
.queued-file-meta {
  display: flex;
  align-items: baseline;
  gap: 8px;
  min-width: 0;
}
.queued-name {
  font-weight: 500;
  color: var(--color-text, #0f172a);
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.queued-file-status {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.queued-remove-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 22px;
  height: 22px;
  border-radius: 5px;
  border: 0;
  background: transparent;
  color: var(--color-muted, #64748b);
  cursor: pointer;
  transition: background-color 140ms ease, color 140ms ease;
}
.queued-remove-btn:hover:not(:disabled) {
  background: var(--color-danger-bg, #fef2f2);
  color: var(--color-danger, #dc2626);
}
.queued-msg {
  grid-column: 1 / -1;
  font-size: 11.5px;
  color: #b91c1c;
}

.upload-submit-btn {
  width: 100%;
}

.admin-img-grid {
  display: grid;
  gap: 10px;
}
.admin-img-card {
  padding: 11px 12px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}
.admin-img-card:hover {
  box-shadow: var(--shadow-card-hover, 0 2px 8px rgba(15, 23, 42, 0.06));
}
.admin-img-card.is-default {
  border-color: var(--color-primary, #2563eb);
  background: var(--color-selected, #eff6ff);
}
.img-thumb-box {
  width: 88px;
  height: 66px;
  border-radius: var(--radius-chip, 6px);
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  position: relative;
  overflow: hidden;
  display: grid;
  place-items: center;
}
.img-thumb-box img {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.img-thumb-box img.failed {
  opacity: 0.25;
}
.img-order-pill {
  position: absolute;
  right: 4px;
  top: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: rgba(15, 23, 42, 0.68);
  color: #ffffff;
  font-size: 10px;
  font-weight: 600;
  line-height: 1.3;
}
.default-tag {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--color-primary, #2563eb);
  color: #ffffff;
  font-size: 10px;
  font-weight: 600;
}
.img-card-body {
  display: grid;
  gap: 5px;
  min-width: 0;
}
.img-card-body p {
  margin: 0;
  font-size: 12.5px;
  color: var(--color-text, #0f172a);
  font-weight: 500;
  overflow-wrap: anywhere;
}
.img-card-actions {
  display: flex;
  align-items: center;
  gap: 2px;
  flex-wrap: wrap;
}
.gallery-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
  padding-top: 10px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}
.dirty-hint {
  color: #b45309;
  font-weight: 500;
}

.blueprint-picker {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.blueprint-opt {
  padding: 12px;
  border: 1px solid var(--color-border-strong, #cbd5e1);
  border-radius: var(--radius-card, 8px);
  background: var(--color-surface, #ffffff);
  text-align: left;
  display: grid;
  gap: 6px;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}
.blueprint-opt:hover:not(:disabled) {
  border-color: var(--color-primary, #2563eb);
  background: var(--color-canvas, #f8fafc);
}
.blueprint-opt.is-selected {
  border-color: var(--color-primary, #2563eb);
  background: var(--color-selected, #eff6ff);
  box-shadow: 0 0 0 2px rgba(37, 99, 235, 0.12);
}
.blueprint-opt:disabled {
  opacity: 0.55;
  cursor: not-allowed;
}
.blueprint-opt-art {
  height: 44px;
  display: flex;
  align-items: center;
  color: var(--color-primary, #2563eb);
}
.blueprint-opt-art :deep(svg) {
  max-height: 40px;
  max-width: 100%;
}
.blueprint-opt strong {
  font-size: 13px;
  color: var(--color-text, #0f172a);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
}
.bp-check {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 999px;
  background: var(--color-primary, #2563eb);
  color: #ffffff;
  flex-shrink: 0;
}
.blueprint-opt small {
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
}

.blueprint-preview {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: 14px;
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas, #f8fafc);
}
.blueprint-preview-art {
  width: 76px;
  height: 60px;
  display: grid;
  place-items: center;
  color: var(--color-primary, #2563eb);
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
  border-radius: var(--radius-chip, 6px);
  flex-shrink: 0;
}
.blueprint-preview-art :deep(svg) {
  max-width: 58px;
  max-height: 44px;
}
.blueprint-preview-body {
  min-width: 0;
  flex: 1 1 220px;
}
.blueprint-preview strong {
  display: block;
  font-size: 13.5px;
  color: var(--color-text, #0f172a);
}
.blueprint-preview p {
  margin: 4px 0 10px;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
}

.form-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 14px;
  border-top: 1px solid var(--color-border, rgba(15, 23, 42, 0.09));
}

.review-box {
  padding: 16px 18px;
  border: 1px solid var(--color-primary-border, #bfdbfe);
  border-left: 4px solid var(--color-primary, #2563eb);
  border-radius: var(--radius-card, 8px);
  background: var(--color-selected, #eff6ff);
  display: grid;
  gap: 12px;
}
.review-head {
  display: flex;
  align-items: center;
  gap: 7px;
  color: var(--color-primary-hover, #1d4ed8);
}
.review-head h3 {
  margin: 0;
  font-size: 14px;
  font-weight: 600;
}
.review-dl {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 0;
  padding: 12px 14px;
  border-radius: var(--radius-chip, 6px);
  background: var(--color-surface, #ffffff);
  border: 1px solid var(--color-primary-border, #bfdbfe);
}
.review-item {
  min-width: 0;
}
.review-dl dt {
  font-size: 11.5px;
  color: var(--color-muted, #64748b);
}
.review-dl dd {
  margin: 2px 0 0;
  font-size: 13px;
  color: var(--color-text, #0f172a);
  font-weight: 500;
  overflow-wrap: anywhere;
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: var(--color-secondary, #475569);
  cursor: pointer;
}
.checkbox-label input {
  accent-color: var(--color-primary, #2563eb);
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 12px;
  color: var(--color-muted, #64748b);
  margin: 0;
}
.mono {
  font-family: var(--font-mono, ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace);
}

.state-panel {
  padding: 44px 24px;
  text-align: center;
  display: grid;
  justify-items: center;
  gap: 10px;
}
.state-panel h2 {
  margin: 0;
  font-size: 16px;
  color: var(--color-text, #0f172a);
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: var(--color-secondary, #475569);
}

.skeleton-bar {
  height: 12px;
  border-radius: 999px;
  background: linear-gradient(90deg, #f1f5f9 25%, #e2e8f0 50%, #f1f5f9 75%);
  background-size: 200% 100%;
  animation: cm-shimmer 1.4s ease-in-out infinite;
}
.skeleton-bar.w-sm { width: 120px; }
.skeleton-bar.w-md { width: 220px; }
.skeleton-bar.w-lg { width: 320px; max-width: 100%; }

@keyframes cm-shimmer {
  0% { background-position: 200% 0; }
  100% { background-position: -200% 0; }
}

@media (max-width: 1020px) {
  .admin-layout {
    grid-template-columns: 1fr;
  }
  .blueprint-picker {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}
@media (max-width: 720px) {
  .admin-form-grid,
  .blueprint-picker,
  .review-dl {
    grid-template-columns: 1fr;
  }
}
</style>
