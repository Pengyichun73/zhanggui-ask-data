# AI 请求、结果块与界面动作契约草案

状态：**M3代码定稿，默认关闭，未上线及运行验收**（2026-12-08）。后端API使用snake_case，前端Block延续camelCase，不改旧字段风格。实现详见仓库根目录 `deploy/m3-catalog-copilot.md`。

## 1. 现有协议保持不变

- mode仍为 `auto/knowledge/analytics/service`，现有无商品上下文的请求保留原语义。
- 复用 `/sessions/{id}/runs`、Run快照、SSE、`attempt/sequence` 和块版本；不另建 `/chat` 或第二套浏览器WebSocket。
- 保留 `DeliveryMetadata` 的 `id/order/deliveryVersion/deliveryState`。新块通过现有 `block.upsert` 交付；不伪造字符delta表示商品载入。
- `options` 仍代表后端可继续的交互；`ui_action`不是客服action，不调用 `/sessions/{id}/actions` 绕过Flow状态校验。

## 2. 请求扩展提案

CreateRunRequest已增加可选 `catalog_context`，字段冻结如下：

| 字段 | 提案含义 |
|---|---|
| `schema_version` | 固定 `catalog-context.v1` |
| `context_id` | 当前标签页上下文身份，严格格式和长度校验 |
| `context_version` | 正整数，本地视图／绑定版本，不是权限版本 |
| `binding` | `unbound/following/pinned`；stale不能提交依赖查询 |
| `view` | 有限枚举 `catalog/product/comparison` |
| `sku_ids` | 去重后的目录标识，最多4个；unbound可为空 |
| `filters` | 可选、与目录API同一schema的规范化条件；不是SQL |
| `category_id / q` | 明确记录目录类目与关键词，不从提问推断筛选 |
| `sort / offset / limit` | 保留当前排序及分页，避免咨询当前页却读取第一页候选 |

只允许 `mode=auto`，不得与 `case_id/expected_case_version` 混用。后端拒绝不存在、不可访问或不符合枚举的对象；不信任客户端传来的规格、文档正文、权限、目录版本或厂商参数。

服务端快照已冻结为 `input_json.catalog_snapshot`，版本 `catalog-snapshot.v1`，不新增表。幂等摘要包含原始完整请求上下文，先检查旧任务再解析快照；同键同请求返回同Run，同键改SKU／绑定／条件返回409。

## 3. 商品卡块

```typescript
type ProductCardsBlock = DeliveryMetadata & {
  type: 'product_cards'
  schemaVersion: 'catalog-blocks.v1'
  items: ProductCardItem[]
  fallbackText: string
}
```

`ProductCardItem`已冻结为 `skuId/name/brand/modelCode/catalogVersion/specificationSummary/documentCount`。最多6项、每项最多4条规格摘要；资料数量只代表关联条数。M3不发送商品图片，不接受模型直接制造商品对象。

候选选择可以由模型解释，但卡片事实由目录服务装配。推荐理由与规格事实分开：同功率、同电压不是兼容性保证。没有候选时输出诚实文本或空态，不生成示例商品作为真实结果。

## 4. 界面动作块

```typescript
type StorefrontAction =
  | { kind: 'apply_filters'; filters: CatalogFilters }
  | { kind: 'open_product'; skuId: string }
  | { kind: 'highlight_spec'; skuId: string; attributeId: string }
  | { kind: 'open_comparison'; skuIds: string[] }

type UiActionBlock = DeliveryMetadata & {
  type: 'ui_action'
  schemaVersion: 'storefront-actions.v1'
  actionId: string
  contextId: string
  contextVersion: number
  action: StorefrontAction
  fallbackText: string
}
```

`contextId` 已在M3采用，避免刷新、标签页或版本计数重置后旧建议碰巧匹配；不新增独立数据库实体。originRunId沿用现有ResultBlocks宿主传递，不接受模型自称属于另一Run。`apply_filters.filters` 冻结为 `{category_id, q, filters}`，使用目录筛选校验并重置到第一页。

### 调度顺序

1. 严格解析type、schemaVersion、受限字段和长度；重复或无效actionId不具备可执行状态。
2. 从宿主确认动作来自可读Run，核对当前contextId／version、快照对象和目录可访问性；取消、失效或上下文过期的建议不可执行。
3. 用户明确点击确认后，按4类白名单分支执行。`open_comparison`去重且最多4项，属性必须属于指定SKU的类目定义。
4. 路由由应用自身构造，筛选由同一CatalogFilters schema解析；不执行JavaScript、任意链接、DOM Selector、支付、订单操作或PDF授权请求。
5. 防止连续点击并校验页面／Store实际更新后显示Applied。仅表明本浏览器界面改变；失败显示Rejected，不显示业务成功，不自动重试。

普通跳转建议也不能在收SSE时自动执行。历史恢复只渲染内容及失效／待确认提示，不重放动作。跨刷新不猜测以前是否Applied；本页动作状态不写进原后端Run执行成功状态。

## 5. 展示与安全降级

- `result-contract.ts`、`types.ts`、具体块组件和content-events链路都需支持新增类型，后端交付schema也要有对称校验。
- schema未知、字段无效或动作不可支持时，只显示长度有界、按普通文本转义的fallbackText／通用说明，不显示可执行按钮。
- 商品推荐的静态比较由可信目录规格派生，不依赖模型做单位换算；初期不新增ProductCompareBlock协议。
- 先部署能够安全识别并降级新块的前端，再允许后端发新块；默认关闭生产开关，确认新旧客户端共存策略后开启。
- 取消／权限失效清理仍由原事件归约器负责，不能为了保留推荐卡而忽略blocks.reset、block.invalidated或readDenied。
- 已完成Run只表示计算结束，不表示建议已确认、清单已保存或服务问题已解决。

## 6. 缓存与调用成本

目录GET可评审短TTL私有缓存；带owner或受限资料的投影必须隔离身份和版本，不缓存拒绝结果。知识答案、任务和SSE继续遵守原策略；每次按键不调用LLM。

前端筛选读取取消过期请求、合并同SKU并发读取；后端阻塞向量／文件客户端继续走现有线程边界和有界并发。不得把订单授权、版本复核或取消fence投递成“稍后完成”的消息来追求速度。
