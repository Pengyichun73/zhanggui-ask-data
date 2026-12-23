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
  <section v-if="access.loading.value" class="catalog-read-state" role="status">正在读取管理权限…</section>
  <section v-else-if="access.error.value || !access.data.value?.can_manage" class="catalog-read-state"><h1>商品管理未开放或没有权限</h1><p>普通选型用户不显示商品写入入口。页面不以本地开关替代服务端权限。</p><button type="button" class="button secondary" @click="access.refresh">重新读取权限</button><a href="#/catalog">返回目录</a></section>
  <section v-else class="catalog-admin" @error.capture="failedImage">
    <div class="view-header"><div><h1>{{ skuId ? '维护商品与图库' : '商品管理' }}</h1><p class="view-subtitle">管理员可维护目录、图库及有厂商依据的规格。</p></div><a class="btn-secondary tactile" href="#/catalog/manage">返回待办与新建商品</a></div>
    <CatalogGovernance v-if="!skuId" :blocked="blocked" />
    <SpecReview v-if="read.data.value" :detail="read.data.value.detail" :blocked="blocked" @saved="saved" />
    <section v-if="pendingCatalogCommand" class="catalog-read-state" role="status"><h2>原管理请求回执待核对</h2><p>请先读取原请求或使用当前页面保留的原请求重试，不会自动创建另一笔。</p><button class="button secondary" type="button" :disabled="catalogWriting" @click="recover()">读取原请求回执</button><button class="catalog-text-button" type="button" :disabled="catalogWriting" @click="recover(true)">使用原请求重试</button></section>
    <p v-if="error" class="catalog-read-error" role="alert">{{ error }}</p><p v-if="notice" class="catalog-reading-note" role="status">{{ notice }}</p>
    <section v-if="galleryStale" class="catalog-read-state" role="status"><p>写入回执已确认，但图库展示尚未刷新。请先读取最新图库，不要重复上传。</p><button type="button" class="button secondary" :disabled="catalogWriting || uploading" @click="refreshGallery().catch(() => {})">重新读取图库</button></section>
    <section v-if="read.loading.value || metadata.loading.value" class="catalog-read-state" role="status">正在读取当前目录和版本…</section>
    <section v-if="read.error.value || metadata.error.value" class="catalog-read-state" role="alert"><p>{{ read.error.value?.message ?? metadata.error.value?.message }}</p><button class="button secondary" type="button" :disabled="blocked" @click="read.refresh(); metadata.refresh()">重新读取，不覆盖服务器</button></section>
    <div class="admin-layout">
    <section id="product-gallery-section" class="section-card">
      <h2>商品图库</h2>
      <p v-if="!skuId" class="catalog-reading-note">先创建商品，再上传有展示许可的图片；未保存前不会上传文件。</p>
      <p v-else-if="!access.data.value.media_enabled" class="catalog-reading-note">图库未开放，请维护者准备图库表、服务器MinIO私有桶和专用凭据。</p>
      <template v-else-if="read.data.value">
        <p class="catalog-reading-note">最多12张，每张2MiB；只接受PNG、JPEG、WebP。本机处理并移除EXIF后保存到服务器MinIO，不另存上传原件。</p>
        <div class="upload-dropzone" @dragover.prevent @drop.prevent="dropped"><label>拖入图片或多选文件<input type="file" multiple accept="image/png,image/jpeg,image/webp" :disabled="blocked" @change="picked" /></label><p>PNG / JPEG / WebP · 最多12张 · 单张2MiB</p></div>
        <div class="admin-form-grid">
          <label class="facet-field">图片来源说明<textarea v-model="imageNote" class="admin-textarea" maxlength="1024" :disabled="blocked" placeholder="例如本人拍摄或厂商授权出处"></textarea></label>
          <label class="facet-field">展示许可<textarea v-model="imageLicense" class="admin-textarea" maxlength="512" :disabled="blocked"></textarea></label>
          <label class="facet-field full-span">可选厂商来源URL<input v-model="imageSource" class="admin-input" type="url" maxlength="2048" :disabled="blocked" /></label>
          <label class="management-checkbox"><input v-model="rights" type="checkbox" :disabled="blocked" />我已确认拥有这些图片的展示许可</label>
        </div>
        <ul><li v-for="(item, index) in queued" :key="index">{{ item.file.name }} · {{ item.status }} <span v-if="item.message">{{ item.message }}</span></li></ul>
        <button class="btn-primary tactile" type="button" :disabled="blocked || !rights || !imageNote.trim() || !imageLicense.trim() || !queued.length" @click="upload">逐个上传所选图片</button>
        <p v-if="!gallery?.images.length" class="catalog-reading-note">暂无管理图片，货架仍使用原授权单图或品类示意。</p>
        <div class="admin-img-grid"><article v-for="(image, index) in images" :key="image.id" :class="['admin-img-card', { 'is-default': image.id === defaultId }]">
          <div class="admin-img-thumb"><img :src="catalogMediaUrl(image.url)" :alt="image.alt" width="160" height="120" loading="lazy" /><span v-if="image.id === defaultId" class="admin-default-tag">{{ image.isDefault ? '当前默认' : '默认待保存' }}</span></div>
          <p>{{ image.sourceNote }}</p>
          <label class="management-checkbox"><input v-model="defaultId" type="radio" :value="image.id" name="catalog-default-image" :disabled="blocked" />{{ image.isDefault ? '当前默认预览' : '设为默认（待保存）' }}</label>
          <div class="admin-img-actions">
            <button type="button" class="catalog-text-button" :disabled="blocked || index === 0" @click="move(index, -1)">上移</button>
            <button type="button" class="catalog-text-button" :disabled="blocked || index === images.length - 1" @click="move(index, 1)">下移</button>
            <button type="button" class="catalog-text-button" :disabled="blocked" @click="deleting = image.id">移除图片</button>
          </div>
        </article></div>
        <p v-if="dirtyGallery" role="status">默认图或顺序尚未保存，货架仍以服务器数据为准。</p>
        <button v-if="images.length" class="btn-primary tactile" type="button" :disabled="blocked || !dirtyGallery" @click="saveGallery">保存顺序与默认预览</button>
        <section v-if="deleting" class="catalog-read-state"><h3>确认移除此图片？</h3><p>从图库移除后，该图片入口失效；删除默认图时使用剩余第一张，无剩余时恢复原授权单图或品类示意。</p><button type="button" class="button secondary" :disabled="blocked" @click="remove">确认移除</button><button type="button" class="catalog-text-button" :disabled="blocked" @click="deleting = ''">取消</button></section>
      </template>
    </section>
    <form v-if="metadata.data.value && (!skuId || read.data.value)" class="section-card admin-product-form" @submit.prevent="prepare">
      <h2>商品基本资料</h2><fieldset :disabled="blocked || !!review"><legend>{{ skuId ? `当前目录版本 ${expectedVersion}` : '在现有类目中创建独立商品' }}</legend>
      <section class="form-section"><h3>基础标识</h3><div class="admin-form-grid"><label class="facet-field">细分类目 <span class="required-mark">*</span><AppSelect v-model="form.category_id" :options="categoryOptions" :disabled="!!skuId || blocked || !!review" required aria-label="细分类目" placeholder="选择已登记类目" /></label><label class="facet-field">名称 <span class="required-mark">*</span><input v-model="form.name" class="admin-input" required maxlength="255" /></label><label class="facet-field">品牌 <span class="required-mark">*</span><input v-model="form.brand" class="admin-input" required maxlength="128" /></label><label class="facet-field">型号 <span class="required-mark">*</span><input v-model="form.model_code" class="admin-input" required maxlength="191" /></label><label class="facet-field">系列<input v-model="form.series" class="admin-input" maxlength="128" /></label><label class="facet-field">型号说明<input v-model="form.variant_label" class="admin-input" maxlength="128" /></label></div></section>
      <section class="form-section"><h3>厂商出处与说明</h3><div class="admin-form-grid"><label class="facet-field">资料标题 <span class="required-mark">*</span><input v-model="form.source_title" class="admin-input" required maxlength="255" /></label><label class="facet-field">厂商来源URL<input v-model="form.source_url" class="admin-input" type="url" maxlength="2048" placeholder="可留空；仅允许厂商HTTPS域名" /></label><label class="facet-field full-span">基本说明<textarea v-model="form.description" class="admin-textarea" maxlength="8000" rows="3"></textarea></label><label class="facet-field full-span">来源说明 <span class="required-mark">*</span><textarea v-model="form.source_note" class="admin-textarea" required maxlength="8000" rows="3"></textarea></label></div></section>
      <section class="form-section blueprint-section">
        <h3>默认外观蓝图</h3>
        <template v-if="!skuId">
          <p class="catalog-reading-note">点击下方品类蓝图可切换对应类目；无商品图时自动作为默认外观，不写入技术规格。</p>
          <p v-if="blueprintNotice" class="blueprint-notice" role="status">{{ blueprintNotice }}</p>
          <div class="blueprint-picker" role="group" aria-label="选择商品类目和默认外观蓝图">
            <button v-for="choice in blueprintChoices" :key="choice.category.id" type="button" :class="['blueprint-opt', { 'is-selected': form.category_id === choice.category.id }]" :aria-pressed="form.category_id === choice.category.id" :disabled="blocked || !!review" @click="selectBlueprint(choice.category.id, choice.category.name)">
              <span class="blueprint-opt-art" aria-hidden="true" v-html="getSchematicSvg(choice.id)"></span>
              <span class="blueprint-opt-name">{{ choice.category.name }}<span v-if="form.category_id === choice.category.id" class="blueprint-opt-check" aria-hidden="true">✓</span></span>
              <small>{{ choice.label }}蓝图 · 品类示意，非实拍</small>
            </button>
          </div>
          <p v-if="!blueprintChoices.length" class="catalog-reading-note">类目尚不可读，请使用上方重新读取入口，不提供虚构类目。</p>
        </template>
        <article v-else class="blueprint-preview"><span aria-hidden="true" v-html="getSchematicSvg(blueprint)"></span><div><strong>{{ currentCategory?.name ?? '当前类目' }}</strong><p>当前蓝图：{{ currentBlueprintLabel }}。无商品图时显示品类示意，不代表实物，不写入技术规格。</p><button type="button" class="button secondary" @click="focusGallery">前往上传实拍图</button></div></article>
      </section>
      <div class="form-actions"><p class="catalog-reading-note">技术参数未登记时保持未知，不根据名称自动补齐。</p><button class="btn-primary tactile" type="submit">核对保存内容</button></div></fieldset>
      <section v-if="review" class="catalog-read-state"><h2>确认目录变更</h2><dl class="management-review"><div v-for="(value, field) in review" :key="field"><dt>{{ ({name:'名称',brand:'品牌',model_code:'型号',series:'系列',variant_label:'型号说明',description:'基本说明',source_title:'资料标题',source_url:'厂商链接',source_note:'来源说明',category_id:'类目',expected_version:'基准版本'} as Record<string,string>)[field] ?? '目录字段' }}</dt><dd>{{ value ?? '未填写' }}</dd></div></dl><button class="btn-primary tactile" type="button" :disabled="blocked" @click="save">确认保存到目录</button><button class="btn-secondary tactile" type="button" :disabled="blocked" @click="review = null">返回修改</button></section>
    </form>
    </div>
  </section>
</template>
