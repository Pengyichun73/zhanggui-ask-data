<script setup lang="ts">
import { catalogMediaUrl } from '../../../services/catalog'
import type { CatalogGallery } from '../types'

defineProps<{ images: CatalogGallery['images']; dirtyGallery: boolean; blocked: boolean }>()
const defaultId = defineModel<string>('defaultId', { required: true })
const deleting = defineModel<string>('deleting', { required: true })
const emit = defineEmits<{ move: [index: number, step: number]; save: []; remove: [] }>()
</script>

<template>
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
        <p>来源说明 · {{ image.sourceNote || '未登记' }}</p>
        <p v-if="image.alt">{{ image.alt }}</p>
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
            class="text-button"
            :disabled="blocked || index === 0"
            @click="emit('move', index, -1)"
          >
            上移
          </button>
          <button
            type="button"
            class="text-button"
            :disabled="blocked || index === images.length - 1"
            @click="emit('move', index, 1)"
          >
            下移
          </button>
          <button
            type="button"
            class="button secondary danger-action"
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
      class="button primary"
      type="button"
      :disabled="blocked || !dirtyGallery"
      @click="emit('save')"
    >
      保存顺序与默认预览
    </button>
  </div>

  <section v-if="deleting" class="cm-alert warning" role="alert">
    <div class="alert-body">
      <strong>确认移除图片？</strong>
      <p>{{ images.find(image => image.id === deleting)?.alt || deleting }}</p>
      <p>从图库移除后，该图片入口失效；删除默认图时使用剩余第一张。</p>
    </div>
    <div class="inline-actions">
      <button type="button" class="button danger-action" :disabled="blocked" @click="emit('remove')">
        确认移除
      </button>
      <button type="button" class="text-button" :disabled="blocked" @click="deleting = ''">
        取消
      </button>
    </div>
  </section>
</template>

<style scoped>
.admin-img-grid {
  display: grid;
  gap: 10px;
}
.admin-img-card {
  padding: 11px 12px;
  border: 1px solid var(--color-border);
  border-radius: var(--radius-card, 8px);
  background: var(--color-canvas);
  display: grid;
  grid-template-columns: 88px minmax(0, 1fr);
  gap: 12px;
  align-items: center;
  transition: border-color 140ms ease, background-color 140ms ease, box-shadow 140ms ease;
}
.admin-img-card:hover {
  box-shadow: var(--shadow-card-hover);
}
.admin-img-card.is-default {
  border-color: var(--color-primary);
  background: var(--color-selected);
}
.img-thumb-box {
  width: 88px;
  height: 66px;
  border-radius: var(--radius-chip, 6px);
  background: var(--color-surface);
  border: 1px solid var(--color-border);
  position: relative;
  overflow: hidden;
  display: grid;
  place-items: center;
}
.img-thumb-box img {
  width: 100%;
  height: 100%;
  object-fit: contain;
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
  background: var(--color-media-overlay);
  color: var(--color-media-ink);
  font-size: 12px;
  font-weight: 600;
  line-height: 1.3;
}
.default-tag {
  position: absolute;
  left: 4px;
  bottom: 4px;
  padding: 1px 5px;
  border-radius: 4px;
  background: var(--color-primary);
  color: var(--color-on-primary);
  font-size: 12px;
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
  color: var(--color-text);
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
  border-top: 1px solid var(--color-border);
}
.dirty-hint {
  color: var(--color-warning);
  font-weight: 500;
}
.checkbox-label { display: flex; align-items: center; gap: 6px; font-size: 13px; }
.cm-alert { padding: 12px; border: 1px solid var(--color-warning-border); background: var(--color-warning-bg); border-radius: 8px; }
.img-card-actions button, .checkbox-label, .gallery-footer button { min-height: 44px; }
@container maintenance (max-width: 540px) {
  .admin-img-card { grid-template-columns: minmax(0, 1fr); }
  .img-thumb-box { width: 100%; height: 148px; }
  .img-thumb-box img { min-height: 0; max-height: 146px; }
  .img-card-actions, .inline-actions { display: flex; flex-wrap: wrap; gap: 8px; }
  .gallery-footer button { width: 100%; white-space: normal; height: auto; }
}
</style>
