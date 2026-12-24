<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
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
let active = true
const blocked = computed(() => catalogWriting.value || uploading.value || !!pendingCatalogCommand.value || galleryStale.value)
const images = computed(() => ordered.value.flatMap(id => gallery.value?.images.filter(image => image.id === id) ?? []))
const blueprint = computed(() => form.value.category_id ? resolveBlueprintKey(form.value.category_id, metadata.data.value?.items.find(item => item.id === form.value.category_id)?.name ?? '') : null)
const categoryOptions = computed(() => metadata.data.value?.items.map(category => ({ value: category.id, label: category.name })) ?? [])
const blueprintChoices = computed(() => [...(metadata.data.value?.items ?? [])].sort((first, second) => blueprintOrder(first.id) - blueprintOrder(second.id)).map(category => {
  const id = resolveBlueprintKey(category.id, category.name)
  return { category, id, label: blueprintLabel(id) }
}))
const currentCategory = computed(() => metadata.data.value?.items.find(item => item.id === form.value.category_id))
const currentBlueprintLabel = computed(() => blueprintLabel(blueprint.value))
const blueprintNotice = ref('')
function selectBlueprint(categoryId: string, label: string) {
  if (props.skuId || blocked.value || review.value || !metadata.data.value?.items.some(category => category.id === categoryId)) return
  form.value.category_id = categoryId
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
watch(() => props.skuId, () => { form.value = empty(); review.value = null; gallery.value = null; queued.value = []; error.value = ''; notice.value = '' })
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
  const { category_id, ...fields } = form.value
  review.value = { ...fields, series: fields.series || null, variant_label: fields.variant_label || null, source_url: fields.source_url || null,
    ...(props.skuId ? { expected_version: expectedVersion.value } : { category_id }) }
}
async function saved(value: { sku_id: string; catalog_version: number }) {
  notice.value = `服务器已确认目录版本 ${value.catalog_version}；未写入订单或知识库。`
  review.value = null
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
  if (list.length + (gallery.value?.images.length ?? 0) > 12 || list.some(file => file.size > 2 * 1024 * 1024 || !['image/png', 'image/jpeg', 'image/webp'].includes(file.type))) { error.value = '每张图片最多2MiB，仅PNG/JPEG/WebP，图库合计最多12张。'; return }
  queued.value = list.map(file => ({ file, status: '待上传', message: '' }))
}
function picked(event: Event) { if (event.target instanceof HTMLInputElement && event.target.files) files(event.target.files) }
function dropped(event: DragEvent) { if (event.dataTransfer?.files) files(event.dataTransfer.files) }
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
    notice.value = '服务器已确认图片顺序与默认预览。'; await refreshGallery()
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
      <div class="view-header">
        <div>
          <span class="cm-eyebrow">CATALOG MANAGEMENT</span>
          <h1>{{ skuId ? '维护商品与图库' : '商品管理' }}</h1>
          <p>管理员可维护目录、图库及有厂商依据的规格；所有写入均执行乐观锁版本校验。</p>
        </div>
        <a class="cm-btn" href="#/catalog/manage">返回待办与新建商品</a>
      </div>

      <CatalogGovernance v-if="!skuId" :blocked="blocked" />
      <SpecReview v-if="read.data.value" :detail="read.data.value.detail" :blocked="blocked" @saved="saved" />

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

      <div class="admin-layout">
        <section id="product-gallery-section" class="cm-panel section-card">
          <div class="section-head">
            <h2>商品图库</h2>
            <span v-if="skuId" class="cm-badge neutral mono">{{ images.length }} / 12 张</span>
          </div>

          <p v-if="!skuId" class="muted-small">先创建商品，再上传有展示许可的图片；未保存前不会上传文件。</p>
          <p v-else-if="!access.data.value.media_enabled" class="muted-small">图库未开放，请维护者准备图库表、服务器 MinIO 私有桶和专用凭据。</p>

          <template v-else-if="read.data.value">
            <p class="muted-small">最多 12 张，每张 ≤ 2MiB（PNG / JPEG / WebP）。处理并移除 EXIF 后存入私有桶。</p>

            <div class="upload-dropzone" @dragover.prevent @drop.prevent="dropped">
              <label class="cm-btn cm-btn-sm dropzone-trigger">
                <span>选择本地实拍图</span>
                <input hidden type="file" multiple accept="image/png,image/jpeg,image/webp" :disabled="blocked" @change="picked" />
              </label>
              <p>PNG / JPEG / WebP · 拖拽或点击多选</p>
            </div>

            <div class="admin-form-grid">
              <div class="field full-span">
                <label for="cm-img-note">图片来源说明</label>
                <div class="input-box">
                  <textarea id="cm-img-note" v-model="imageNote" rows="2" maxlength="1024" :disabled="blocked" placeholder="例如本人拍摄或厂商授权出处" />
                </div>
              </div>
              <div class="field full-span">
                <label for="cm-img-license">展示许可</label>
                <div class="input-box">
                  <textarea id="cm-img-license" v-model="imageLicense" rows="2" maxlength="512" :disabled="blocked" placeholder="例如品牌方书面授权电商展示" />
                </div>
              </div>
              <div class="field full-span">
                <label for="cm-img-url">可选厂商来源 URL</label>
                <div class="input-box">
                  <input id="cm-img-url" v-model="imageSource" type="url" maxlength="2048" :disabled="blocked" placeholder="可留空" />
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
                <span>{{ item.file.name }}</span>
                <span class="cm-badge neutral">{{ item.status }}</span>
                <span v-if="item.message" class="muted-small">{{ item.message }}</span>
              </li>
            </ul>

            <button class="cm-btn cm-btn-primary" type="button" :disabled="blocked || !rights || !imageNote.trim() || !imageLicense.trim() || !queued.length" @click="upload">
              逐个上传所选图片
            </button>

            <p v-if="!gallery?.images.length" class="muted-small">暂无管理图片，货架仍使用原授权单图或品类示意。</p>

            <div v-if="images.length" class="admin-img-grid">
              <article v-for="(image, index) in images" :key="image.id" :class="['admin-img-card', { 'is-default': image.id === defaultId }]">
                <div class="img-thumb-box">
                  <img :src="catalogMediaUrl(image.url)" :alt="image.alt" width="84" height="64" loading="lazy" />
                  <span v-if="image.id === defaultId" class="default-tag">{{ image.isDefault ? '默认' : '待存' }}</span>
                </div>
                <div class="img-card-body">
                  <p>{{ image.sourceNote }}</p>
                  <label class="checkbox-label">
                    <input v-model="defaultId" type="radio" :value="image.id" name="catalog-default-image" :disabled="blocked" />
                    <span>{{ image.isDefault ? '当前默认预览' : '设为默认（待保存）' }}</span>
                  </label>
                  <div class="img-card-actions">
                    <button type="button" class="cm-btn cm-btn-text" :disabled="blocked || index === 0" @click="move(index, -1)">上移</button>
                    <button type="button" class="cm-btn cm-btn-text" :disabled="blocked || index === images.length - 1" @click="move(index, 1)">下移</button>
                    <button type="button" class="cm-btn cm-btn-text" :disabled="blocked" @click="deleting = image.id">移除图片</button>
                  </div>
                </div>
              </article>
            </div>

            <div v-if="images.length" class="gallery-footer">
              <span class="muted-small" role="status">{{ dirtyGallery ? '默认图或顺序尚未保存，货架仍以服务器为准' : '当前顺序与服务器一致' }}</span>
              <button class="cm-btn cm-btn-primary cm-btn-sm" type="button" :disabled="blocked || !dirtyGallery" @click="saveGallery">保存顺序与默认预览</button>
            </div>

            <section v-if="deleting" class="cm-alert warning">
              <div>
                <strong>确认移除此图片？</strong>
                <p>从图库移除后，该图片入口失效；删除默认图时使用剩余第一张。</p>
              </div>
              <div class="inline-actions">
                <button type="button" class="cm-btn cm-btn-sm" :disabled="blocked" @click="remove">确认移除</button>
                <button type="button" class="cm-btn cm-btn-text" :disabled="blocked" @click="deleting = ''">取消</button>
              </div>
            </section>
          </template>
        </section>

        <form v-if="metadata.data.value && (!skuId || read.data.value)" class="cm-panel section-card admin-product-form" @submit.prevent="prepare">
          <div class="section-head">
            <h2>商品基本资料</h2>
            <span class="cm-badge info mono">{{ skuId ? `当前目录版本 v${expectedVersion}` : '在现有类目中创建独立商品' }}</span>
          </div>

          <fieldset class="form-fieldset" :disabled="blocked || !!review">
            <div class="form-section">
              <h3>基础标识</h3>
              <div class="admin-form-grid">
                <div class="field">
                  <span>细分类目 <span class="req">*</span></span>
                  <AppSelect v-model="form.category_id" :options="categoryOptions" :disabled="!!skuId || blocked || !!review" required aria-label="细分类目" placeholder="选择已登记类目" />
                </div>
                <div class="field">
                  <label for="cm-name">名称 <span class="req">*</span></label>
                  <div class="input-box"><input id="cm-name" v-model="form.name" required maxlength="255" /></div>
                </div>
                <div class="field">
                  <label for="cm-brand">品牌 <span class="req">*</span></label>
                  <div class="input-box"><input id="cm-brand" v-model="form.brand" required maxlength="128" /></div>
                </div>
                <div class="field">
                  <label for="cm-model">型号 <span class="req">*</span></label>
                  <div class="input-box"><input id="cm-model" v-model="form.model_code" required maxlength="191" /></div>
                </div>
                <div class="field">
                  <label for="cm-series">系列</label>
                  <div class="input-box"><input id="cm-series" v-model="form.series" maxlength="128" /></div>
                </div>
                <div class="field">
                  <label for="cm-variant">型号说明</label>
                  <div class="input-box"><input id="cm-variant" v-model="form.variant_label" maxlength="128" /></div>
                </div>
              </div>
            </div>

            <div class="form-section">
              <h3>厂商出处与说明</h3>
              <div class="admin-form-grid">
                <div class="field">
                  <label for="cm-src-title">资料标题 <span class="req">*</span></label>
                  <div class="input-box"><input id="cm-src-title" v-model="form.source_title" required maxlength="255" /></div>
                </div>
                <div class="field">
                  <label for="cm-src-url">厂商来源 URL</label>
                  <div class="input-box"><input id="cm-src-url" v-model="form.source_url" type="url" maxlength="2048" placeholder="可留空；仅允许厂商 HTTPS 域名" /></div>
                </div>
                <div class="field full-span">
                  <label for="cm-desc">基本说明</label>
                  <div class="input-box"><textarea id="cm-desc" v-model="form.description" maxlength="8000" rows="3" /></div>
                </div>
                <div class="field full-span">
                  <label for="cm-src-note">来源说明 <span class="req">*</span></label>
                  <div class="input-box"><textarea id="cm-src-note" v-model="form.source_note" required maxlength="8000" rows="3" /></div>
                </div>
              </div>
            </div>

            <div class="form-section">
              <h3>默认外观蓝图</h3>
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
                    <strong><span>{{ choice.category.name }}</span><span>{{ form.category_id === choice.category.id ? '✓' : '' }}</span></strong>
                    <small>{{ choice.label }}蓝图 · 品类示意</small>
                  </button>
                </div>
                <p v-if="!blueprintChoices.length" class="muted-small">类目尚不可读，请使用上方重新读取入口，不提供虚构类目。</p>
              </template>
              <article v-else class="blueprint-preview">
                <span class="blueprint-preview-art" aria-hidden="true" v-html="getSchematicSvg(blueprint)"></span>
                <div>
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

          <section v-if="review" class="review-box">
            <h3>确认目录变更（提交前核对）</h3>
            <dl class="review-dl">
              <div v-for="(value, field) in review" :key="field">
                <dt>{{ ({ name: '名称', brand: '品牌', model_code: '型号', series: '系列', variant_label: '型号说明', description: '基本说明', source_title: '资料标题', source_url: '厂商链接', source_note: '来源说明', category_id: '类目', expected_version: '基准版本' } as Record<string, string>)[field] ?? '目录字段' }}</dt>
                <dd>{{ value ?? '未填写' }}</dd>
              </div>
            </dl>
            <div class="inline-actions">
              <button class="cm-btn cm-btn-primary" type="button" :disabled="blocked" @click="save">确认保存到目录</button>
              <button class="cm-btn" type="button" :disabled="blocked" @click="review = null">返回修改</button>
            </div>
          </section>
        </form>
      </div>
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
  border-radius: 8px;
  border: 1px solid #cbd5e1;
  background: #ffffff;
  color: #0f172a;
  font-size: 13px;
  font-weight: 500;
  text-decoration: none;
  cursor: pointer;
  white-space: nowrap;
  transition: background-color 140ms ease, border-color 140ms ease;
}
.cm-btn:hover:not(:disabled) {
  background: #f1f5f9;
  border-color: #94a3b8;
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
.cm-btn-sm {
  height: 28px;
  padding: 0 10px;
  font-size: 12px;
  border-radius: 6px;
}
.cm-btn-text {
  border-color: transparent;
  background: transparent;
  color: #2563eb;
  padding: 0 6px;
  height: 26px;
  font-size: 12px;
}
.cm-btn-text:hover:not(:disabled) {
  background: #eff6ff;
}
.cm-btn:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

.cm-badge {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 2px 8px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  line-height: 1.4;
  border: 1px solid transparent;
  white-space: nowrap;
}
.cm-badge.info { background: #eff6ff; color: #2563eb; border-color: #bfdbfe; }
.cm-badge.neutral { background: #f1f5f9; color: #475569; border-color: rgba(15, 23, 42, 0.09); }

.view-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
  flex-wrap: wrap;
}
.cm-eyebrow {
  display: inline-block;
  font-size: 11.5px;
  font-weight: 700;
  color: #2563eb;
  letter-spacing: 0.04em;
}
.view-header h1 {
  margin: 3px 0 4px;
  font-size: 21px;
  font-weight: 700;
  letter-spacing: -0.015em;
  color: #0f172a;
}
.view-header p {
  margin: 0;
  font-size: 13.5px;
  color: #475569;
}

.cm-alert {
  margin: 0;
  padding: 12px 14px;
  border-radius: 8px;
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
}
.cm-alert p { margin: 2px 0 0; }
.cm-alert.danger { background: #fef2f2; border: 1px solid #fecaca; border-left: 4px solid #dc2626; color: #b91c1c; }
.cm-alert.warning { background: #fffbeb; border: 1px solid #fde68a; border-left: 4px solid #d97706; color: #92400e; }
.cm-alert.success { background: #ecfdf5; border: 1px solid #a7f3d0; border-left: 4px solid #047857; color: #047857; }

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
.section-head h2 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  color: #0f172a;
}

.admin-layout {
  display: grid;
  grid-template-columns: 400px minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}

.form-fieldset {
  border: 0;
  padding: 0;
  margin: 0;
  display: grid;
  gap: 16px;
  min-width: 0;
}
.form-section {
  display: grid;
  gap: 12px;
  padding-top: 14px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
}
.form-section:first-of-type {
  padding-top: 0;
  border-top: 0;
}
.form-section h3 {
  margin: 0;
  font-size: 13.5px;
  font-weight: 600;
  color: #0f172a;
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
  color: #475569;
}
.req {
  color: #dc2626;
}

.input-box {
  display: flex;
  align-items: center;
  background: #ffffff;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  padding: 0 11px;
  transition: border-color 140ms ease, box-shadow 140ms ease;
}
.input-box:focus-within {
  border-color: #2563eb;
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
  color: #0f172a;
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
.input-box textarea {
  resize: vertical;
  line-height: 1.5;
}

.upload-dropzone {
  border: 1px dashed #cbd5e1;
  border-radius: 8px;
  background: #f8fafc;
  padding: 18px 14px;
  text-align: center;
  display: grid;
  gap: 6px;
  justify-items: center;
}
.upload-dropzone p {
  margin: 0;
  font-size: 12px;
  color: #64748b;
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
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  padding: 6px 10px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 6px;
}

.admin-img-grid {
  display: grid;
  gap: 10px;
}
.admin-img-card {
  padding: 11px 12px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
  display: grid;
  grid-template-columns: 84px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
}
.admin-img-card.is-default {
  border-color: #2563eb;
  background: #eff6ff;
}
.img-thumb-box {
  width: 84px;
  height: 64px;
  border-radius: 6px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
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
.default-tag {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: #2563eb;
  color: #ffffff;
  font-size: 10px;
  font-weight: 600;
}
.img-card-body {
  display: grid;
  gap: 4px;
  min-width: 0;
}
.img-card-body p {
  margin: 0;
  font-size: 12.5px;
  color: #0f172a;
  font-weight: 500;
  overflow-wrap: anywhere;
}
.img-card-actions {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.gallery-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}

.blueprint-picker {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
}
.blueprint-opt {
  padding: 12px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background: #ffffff;
  text-align: left;
  display: grid;
  gap: 5px;
  cursor: pointer;
  transition: border-color 140ms ease, background-color 140ms ease;
}
.blueprint-opt:hover:not(:disabled) {
  border-color: #2563eb;
  background: #f8fafc;
}
.blueprint-opt.is-selected {
  border-color: #2563eb;
  background: #eff6ff;
}
.blueprint-opt-art {
  height: 44px;
  display: flex;
  align-items: center;
  color: #2563eb;
}
.blueprint-opt-art :deep(svg) {
  max-height: 40px;
  max-width: 100%;
}
.blueprint-opt strong {
  font-size: 13px;
  color: #0f172a;
  display: flex;
  justify-content: space-between;
}
.blueprint-opt small {
  font-size: 11.5px;
  color: #64748b;
}

.blueprint-preview {
  display: flex;
  align-items: center;
  gap: 16px;
  flex-wrap: wrap;
  padding: 14px;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 8px;
  background: #f8fafc;
}
.blueprint-preview-art {
  width: 72px;
  height: 56px;
  display: grid;
  place-items: center;
  color: #2563eb;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.09);
  border-radius: 6px;
  flex-shrink: 0;
}
.blueprint-preview-art :deep(svg) {
  max-width: 56px;
  max-height: 44px;
}
.blueprint-preview strong {
  display: block;
  font-size: 13.5px;
  color: #0f172a;
}
.blueprint-preview p {
  margin: 4px 0 8px;
  font-size: 12.5px;
  color: #475569;
}

.form-footer {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  flex-wrap: wrap;
  padding-top: 12px;
  border-top: 1px solid rgba(15, 23, 42, 0.09);
}

.review-box {
  padding: 16px;
  border: 1px solid #bfdbfe;
  border-left: 4px solid #2563eb;
  border-radius: 8px;
  background: #eff6ff;
  display: grid;
  gap: 12px;
}
.review-box h3 {
  margin: 0;
  font-size: 14px;
  color: #1d4ed8;
}
.review-dl {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 8px 14px;
  margin: 0;
}
.review-dl dt {
  font-size: 11.5px;
  color: #64748b;
}
.review-dl dd {
  margin: 2px 0 0;
  font-size: 13px;
  color: #0f172a;
  font-weight: 500;
  overflow-wrap: anywhere;
}

.checkbox-label {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 12.5px;
  color: #475569;
  cursor: pointer;
}
.checkbox-label input {
  accent-color: #2563eb;
}

.inline-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.muted-small {
  font-size: 12px;
  color: #64748b;
  margin: 0;
}
.mono {
  font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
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
  color: #0f172a;
}
.state-panel p {
  margin: 0;
  max-width: 440px;
  font-size: 13px;
  color: #475569;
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
