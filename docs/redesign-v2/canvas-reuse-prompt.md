# 掌柜智元 V2.0 画板 1:1 布局与样式复用指南（给编码大模型）

## 一、文件放置
1. `frontend/src/styles/v2-workbench.css`：画板完整原生 CSS（含 5 套色调、`@container` 双容器、流体字阶、羽化遮罩、多领域筛选、分页、详情多图画廊、管理员图库网格）。
2. `frontend/src/features/catalog/blueprints.ts`：10 类多领域静态内嵌 SVG 蓝图库与自动推导函数。
3. `reference/zhanggui_v2_workbench.html`：已验收的画板 DOM 与交互参考原件，组件重构时须 1:1 对齐其 DOM 结构与类名。

## 二、Vue SFC 类名映射表（禁止自造新布局或改写样式）
| Vue 组件 | 必须复用的画板容器与类名 |
| :--- | :--- |
| `WorkspaceLayout.vue` | `.workspace` > `.topbar` + `.mobile-scrim` + `.body-shell`（`.catalog-canvas` + `.resize-handle` + `.copilot-panel`） |
| `TopNavigation.vue` | `.brand` + `.pill-track` / `.pill-indicator` / `.pill-btn`（Sliding Pill）+ `.topbar-right`（`.search-box` + `.theme-menu-wrap` + `.icon-btn`） |
| `ProductFilters.vue` | `.faceted-panel` > `.domain-strip-wrap` / `.domain-strip` / `.domain-tab` + `.facet-controls` / `.facet-field` / `.facet-select` + `.facet-footer` / `.active-chips` / `.filter-chip` |
| `ProductCard.vue` | `.product-card` > `.card-visual`（有默认图加 `.has-photo` 渲染 `img.card-photo` + `.card-photo-count`，无图渲染 `getSchematicSvg()`）+ `.card-body` / `.spec-list` / `.card-actions` / `.card-quick-bom` |
| `PaginationControls` | `.pagination-bar` > `.page-controls` / `.page-btn`（当前页 `.is-current`）+ `.page-size-wrap` / `.page-size-select` |
| `ProductDetail.vue` | `.detail-back` + `.detail-hero`（有图渲染 `.detail-gallery` / `.gallery-stage` / `.gallery-track` / `.gallery-slide` / `.gallery-nav` / `.gallery-thumbs`，无图渲染 `.detail-blueprint`）+ `.section-card` / `.spec-table` |
| `ProductComparison.vue` | `.section-card` > `.compare-toolbar` + `.table-wrap` > `.spec-table.compare-table`（差异行 `tr.is-diff`） |
| `SelectionList.vue` | `.section-card` > `.bom-row`（`.qty-stepper` + `.bom-note-input`） |
| `CatalogAdminView.vue` | `.admin-layout` > `.upload-dropzone` + `.admin-img-grid` / `.admin-img-card`（默认图 `.is-default`）+ `.admin-form-grid` / `.blueprint-picker` / `.blueprint-opt` |
| `CopilotPanel.vue` | `.copilot-panel`（折叠态 `.is-collapsed` 显示 `.copilot-rail`，拖拽态 `.is-dragging`）> `.copilot-header` + `.context-bar` + `.copilot-messages`（羽化遮罩）+ `.quick-prompts` + `.composer` |

## 三、严格复用红线
- 直接引入 `v2-workbench.css`，**不要**再引入 Tailwind、Element Plus、Ant Design 或动效库。
- 保留 `design-tokens.css` 与旧路由兼容；新工作台视图统一挂载在 `.workspace` 容器下，切换主题仅操作 `document.documentElement.dataset.theme`（`light` 移除属性，`dark` / `nordic` / `emerald` / `alabaster` 设置对应值）。
- 严格保留「主货架只显示默认预览图、仅详情页支持多图滑动、无图自动回退静态蓝图、AI 动作需白名单确认」四条业务约束。
