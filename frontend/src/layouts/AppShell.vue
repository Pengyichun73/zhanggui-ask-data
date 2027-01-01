<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, provide, ref, useSlots, watch } from 'vue'
import type { CSSProperties } from 'vue'
import TopNavigation from '../components/workspace/TopNavigation.vue'
import GlobalSelectionDock from '../components/workspace/GlobalSelectionDock.vue'
import AdministrationSidebar from '../components/workspace/AdministrationSidebar.vue'
import { administrationNavigation } from '../services/navigation'
import CopilotRail from '../components/workspace/CopilotRail.vue'
import ResizeHandle from '../components/workspace/ResizeHandle.vue'
import { useResizablePanel } from '../composables/useResizablePanel'
import '../workspace.css'

export type AppShellVariant = 'workbench' | 'catalog' | 'admin'
export type AppShellContentWidth = 'standard' | 'fluid' | 'full'

const props = withDefaults(defineProps<{
  variant?: AppShellVariant
  contentWidth?: AppShellContentWidth
  contentInert?: boolean
  assistantAvailable?: boolean
  mainId?: string
}>(), {
  variant: 'catalog',
  contentWidth: 'standard',
  contentInert: false,
  assistantAvailable: undefined,
  mainId: undefined,
})

const emit = defineEmits<{
  toggle: [event: MouseEvent]
  root: [element: HTMLElement]
}>()

const slots = useSlots()
const root = ref<HTMLElement>()
const main = ref<HTMLElement>()
provide('administrationSidebarVisible', computed(() => props.variant === 'admin'))
const administrationPath = ref(window.location.hash.slice(1).split('?')[0])
const administrationPage = computed(() => administrationNavigation.find(item => item.path === administrationPath.value))
function syncAdministrationPath() { administrationPath.value = window.location.hash.slice(1).split('?')[0] }
const panelElement = ref<HTMLElement>()

const hasCopilot = computed(() => props.variant !== 'admin' && props.assistantAvailable !== false && !!slots.copilot)
const navAssistantAvailable = computed(() => props.assistantAvailable ?? hasCopilot.value)
const resolvedMainId = computed(() => props.mainId ?? (props.variant === 'workbench' ? 'main-content' : 'catalog-main'))

const {
  mode,
  width,
  minimum,
  maximum,
  opened,
  dragging,
  setOpen,
  resize,
  keyboard,
  resetWidth,
} = useResizablePanel(root)

const copilotModal = computed(() => hasCopilot.value && mode.value !== 'docked' && opened.value)
const layoutStyle = computed(() => (hasCopilot.value ? { '--copilot-w': `${width.value}px` } : undefined) as CSSProperties | undefined)

let trigger: HTMLElement | undefined

onMounted(() => {
  window.addEventListener('hashchange', syncAdministrationPath)
  if (root.value) emit('root', root.value)
})

function focusMain() {
  const target = main.value ?? document.getElementById(resolvedMainId.value)
  target?.focus({ preventScroll: true })
}

function returnFocus() {
  void nextTick(() => {
    const target = trigger?.isConnected && trigger.getClientRects().length && !trigger.closest('[inert]')
      ? trigger
      : document.getElementById('catalog-copilot-trigger')
    target?.focus({ preventScroll: true })
  })
}

function closeCopilot() {
  setOpen(false)
  returnFocus()
}

function toggleCopilot(event: MouseEvent) {
  emit('toggle', event)
  if (!hasCopilot.value) return
  if (opened.value) {
    closeCopilot()
    return
  }
  if (event.currentTarget instanceof HTMLElement) trigger = event.currentTarget
  setOpen(true)
  void nextTick(() => {
    panelElement.value?.querySelector<HTMLButtonElement>('button:not(:disabled)')?.focus({ preventScroll: true })
  })
}

function onKeydown(event: KeyboardEvent) {
  if (event.defaultPrevented || !hasCopilot.value || !opened.value || !panelElement.value?.contains(event.target as Node)) return
  if (event.key === 'Escape') {
    event.preventDefault()
    event.stopPropagation()
    closeCopilot()
    return
  }
  if (event.key !== 'Tab' || !copilotModal.value) return
  const controls = Array.from(
    panelElement.value.querySelectorAll<HTMLElement>(
      'button:not(:disabled),a[href],textarea:not(:disabled),input:not(:disabled),[tabindex="0"]',
    ),
  ).filter(element => element.getClientRects().length > 0)
  const first = controls[0]
  const last = controls.at(-1)
  if (event.shiftKey && (document.activeElement === first || document.activeElement === panelElement.value)) {
    event.preventDefault()
    last?.focus()
  } else if (!event.shiftKey && document.activeElement === last) {
    event.preventDefault()
    first?.focus()
  }
}

watch(copilotModal, (isModal, _, onCleanup) => {
  if (!isModal) return
  const previousOverflow = document.body.style.overflow
  document.body.style.overflow = 'hidden'
  onCleanup(() => {
    document.body.style.overflow = previousOverflow
  })
})

watch(hasCopilot, available => {
  if (!available && mode.value === 'overlay') setOpen(false)
})

watch(mode, (nextMode, prevMode) => {
  if (prevMode === 'docked' && nextMode !== 'docked' && panelElement.value?.contains(document.activeElement)) {
    returnFocus()
  }
})

onBeforeUnmount(() => {
  window.removeEventListener('hashchange', syncAdministrationPath)
  trigger = undefined
})

defineExpose({
  focusMain,
  revealMain() {
    if (copilotModal.value) {
      setOpen(false)
      void nextTick(() => focusMain())
    }
  },
  revealCopilot() {
    if (!hasCopilot.value) return
    if (document.activeElement instanceof HTMLElement) trigger = document.activeElement
    setOpen(true)
    void nextTick(() => {
      const target = panelElement.value?.querySelector<HTMLElement>('textarea:not(:disabled)')
        ?? panelElement.value?.querySelector<HTMLElement>('button:not(:disabled)')
      target?.focus({ preventScroll: true })
    })
  },
})
</script>

<template>
  <div
    ref="root"
    :class="[
      'workspace',
      'app-shell-unified',
      `app-shell-variant-${variant}`,
      {
        'app-shell': variant === 'workbench',
        'is-dragging': dragging,
      },
    ]"
    :style="layoutStyle"
    @keydown="onKeydown"
  >
    <button
      v-if="hasCopilot"
      :class="['mobile-scrim', { 'is-open': copilotModal }]"
      type="button"
      tabindex="-1"
      aria-label="关闭伴随助手覆层"
      :hidden="!copilotModal"
      @click="closeCopilot"
    ></button>

    <div class="app-shell-main-column" :class="{ 'main-shell': variant === 'workbench' }" :inert="contentInert">
      <div class="app-shell-header-wrap" :inert="copilotModal">
        <a class="skip-main" :href="`#${resolvedMainId}`" @click.prevent="focusMain">跳到主内容</a>
        <TopNavigation
          :assistant-available="navAssistantAvailable"
          :opened="hasCopilot && opened"
          :modal="copilotModal"
          @toggle="toggleCopilot"
        >
          <template v-if="$slots['header-leading']" #leading>
            <slot name="header-leading" />
          </template>
          <template v-if="$slots.session" #session>
            <slot name="session" />
          </template>
          <template v-if="$slots['header-actions']" #actions>
            <slot name="header-actions" />
          </template>
        </TopNavigation>
      </div>

      <div v-if="$slots.toolbar" class="workbench-toolbar" :inert="copilotModal">
        <slot name="toolbar" />
      </div>

      <div v-if="variant === 'admin'" class="administration-layout">
        <AdministrationSidebar />
        <main :id="resolvedMainId" ref="main" class="catalog-canvas administration-canvas" tabindex="-1">
          <div class="canvas-inner canvas-inner-fluid">
            <nav v-if="administrationPage" class="administration-breadcrumb" aria-label="面包屑">
              <span class="crumb-root">管理中心</span>
              <span class="crumb-sep" aria-hidden="true">›</span>
              <span class="crumb-group">{{ administrationPage.group }}</span>
              <span class="crumb-sep" aria-hidden="true">›</span>
              <strong class="crumb-current">{{ administrationPage.title }}</strong>
            </nav>
            <slot />
          </div>
        </main>
      </div>

      <div v-else-if="hasCopilot" class="workspace-split" :class="{ 'is-overlay': mode === 'overlay' }">
        <div class="workspace-primary-column" :inert="copilotModal">
          <main
            :id="resolvedMainId"
            ref="main"
            class="catalog-canvas"
            tabindex="-1"
          >
            <div
              :class="[
                'canvas-inner',
                {
                  'canvas-inner-fluid': contentWidth === 'fluid',
                  'canvas-inner-full': contentWidth === 'full',
                },
              ]"
            >
              <slot />
            </div>
          </main>
          <GlobalSelectionDock v-if="administrationPath === '/catalog'" />
        </div>

        <ResizeHandle
          v-if="mode === 'docked' && opened"
          :class="['resize-handle-full', { 'is-dragging': dragging }]"
          :width="width"
          :minimum="minimum"
          :maximum="maximum"
          @resize="resize"
          @keyboard="keyboard"
          @reset="resetWidth"
        />

        <aside
          id="catalog-copilot"
          ref="panelElement"
          :class="[
            'copilot-panel',
            'copilot-full-height',
            {
              'is-collapsed': !opened,
              'is-mobile-open': copilotModal,
              'is-dragging': dragging,
            },
          ]"
          :inert="mode !== 'docked' && !opened"
          :role="copilotModal ? 'dialog' : 'complementary'"
          :aria-modal="copilotModal ? true : undefined"
          aria-labelledby="catalog-copilot-heading"
          tabindex="-1"
        >
          <CopilotRail @open="toggleCopilot" />
          <div class="copilot-full">
            <slot name="copilot" :close="closeCopilot" />
          </div>
        </aside>
      </div>

      <template v-else-if="variant === 'workbench'">
        <slot />
      </template>

      <main
        v-else
        :id="resolvedMainId"
        ref="main"
        class="catalog-canvas"
        tabindex="-1"
      >
        <div
          :class="[
            'canvas-inner',
            {
              'canvas-inner-fluid': contentWidth === 'fluid',
              'canvas-inner-full': contentWidth === 'full',
            },
          ]"
        >
          <slot />
        </div>
      </main>
    </div>

    <slot name="reference" />
  </div>
</template>

<style scoped>
.app-shell-unified {
  display: flex;
  flex-direction: column;
  height: 100dvh;
  overflow: hidden;
}
.app-shell-unified.reference-docked {
  display: grid;
  grid-template-columns: minmax(0, 1fr) var(--layout-reference-docked);
  grid-template-rows: minmax(0, 1fr);
}

.app-shell-main-column {
  display: flex;
  flex-direction: column;
  flex: 1;
  min-height: 0;
  min-width: 0;
}

.app-shell-header-wrap {
  flex: 0 0 auto;
  width: 100%;
}
.skip-main {
  position: fixed;
  top: 8px;
  left: 8px;
  z-index: 110;
  padding: 8px 16px;
  background: var(--color-surface);
  color: var(--color-primary);
  transform: translateY(-160%);
}
.skip-main:focus { transform: none; }

.workspace-split {
  display: flex;
  flex: 1;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.workspace-primary-column {
  display: flex;
  flex: 1 1 auto;
  flex-direction: column;
  min-width: 0;
  min-height: 0;
  overflow: hidden;
}
.workspace-primary-column > main { min-height: 0; }
.app-shell-unified .mobile-scrim.is-open {
  inset: 0;
  z-index: 55;
  background: var(--color-scrim-mobile);
}
.workspace-split.is-overlay .copilot-panel.copilot-full-height {
  position: fixed;
  inset: 0 0 0 auto;
  z-index: var(--z-drawer);
  width: min(440px, 100%);
  height: 100dvh;
  box-shadow: var(--shadow-drawer);
}
.workspace-split.is-overlay .copilot-panel.is-collapsed { display: none; }

.canvas-inner-full {
  max-width: none;
  padding-inline: var(--space-16, 16px);
}
.administration-layout { display: flex; flex: 1; min-height: 0; min-width: 0; }
.administration-canvas { flex: 1; min-width: 0; overflow: auto; background: var(--color-canvas); }
.administration-breadcrumb {
  max-width: 100%;
  overflow-wrap: anywhere;
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  padding: 6px 14px;
  margin-bottom: 18px;
  border-radius: 999px;
  border: 1px solid var(--color-border);
  background: var(--color-surface);
  color: var(--color-secondary);
  font-size: 12.5px;
  box-shadow: var(--shadow-card);
}
.crumb-root { font-weight: 500; }
.crumb-sep { color: var(--color-muted); }
.crumb-group { color: var(--color-secondary); }
.crumb-current { color: var(--color-primary); font-weight: 600; }
.administration-canvas :deep(.catalog-management-form) { max-width: 960px; }
@media (max-width: 1023px) { .administration-layout { flex-direction: column; } }
</style>
