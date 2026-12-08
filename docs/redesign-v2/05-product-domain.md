# 商品领域、来源与确定性 API 草案

以下均为待 M2 冻结的新增模型，不是对现有实体的字段修改，不包含DDL或迁移执行指令。

2026-12-08更新：用户已启动M2，模型、API、导入和前端代码契约已实现，实际字段及边界以仓库根目录 `deploy/m2-catalog.md`、`backend/src/zhanggui/catalog/schemas.py` 为准。本文件保留M0提案；本轮未执行建表、导入或运行验收。

## 1. 最小领域关系

```mermaid
erDiagram
    Category ||--o{ Product : groups
    Product ||--o{ SKU : offers
    Category ||--o{ SpecAttribute : defines
    SKU ||--o{ SpecValue : has
    SpecAttribute ||--o{ SpecValue : types
    SKU ||--o{ DocumentLink : references
    SKU ||--o{ LegacySkuLink : bridges
```

DocumentLink再引用现有知识文档／修订；LegacySkuLink通过 `(source_system, source_sku_id)` 对接旧映射。现有ProductModel与新Product是不同概念，不以同名猜测对应关系。

## 2. 模型职责及候选字段

| 新模型 | 候选字段／约束 | 明确非职责 |
|---|---|---|
| Category | `id,parent_id,name,slug`；父关系无环，首期小类目树 | 不建设复杂分类运营系统 |
| Product | `id,category_id,brand,name,series,description` | 不承载订单或库存 |
| SKU | `id,product_id,model_code,variant_label,catalog_version`；展示型号不作为全局唯一主键 | 不自动复用旧交易SKU为新主键 |
| SpecAttribute | `id,category_id,key,label,value_type,canonical_unit,filterable,comparable,display_order` | 不允许模型任意创建属性或转换规则 |
| SpecValue | SKU／属性、类型化值、原始值／单位、质量状态、来源文档／修订／页码或官网依据 | 不把未知填0，不存模型猜测为事实 |
| DocumentLink | SKU、文档／修订、适用依据、确认状态 | 不授予原件访问权限 |
| LegacySkuLink | 来源系统、旧SKU、新SKU及映射依据；同来源旧SKU首期只指向一个新SKU | 不重写旧表，不宣称演示映射真实 |

建议表名统一 `catalog_` 前缀，使用现有平台库会话工厂。具体 SQL 类型、外键和索引在 M2 定稿；本轮不创建表。图片来源、展示许可及可用资源路径由目录元数据保存，字段归属在 M2 冻结，不加独立媒体微服务。

### 规格表示约定

- 首期仅使用 `number/text/boolean` 的有界属性定义；区间、公差、多值枚举需要时再设计，不把所有格式塞进自由JSON解释器。
- 数值筛选按明确的属性和规范单位执行；数据库数值用适当DECIMAL，API输出十进制字符串，不用字符串字典序比较或JS浮点计算冒充精确计算。
- 保留 `raw_value/raw_unit` 和规范化值；单位换算只能来自确定性白名单。跨维度或规则不明的单位标记不可直接比较。
- 质量状态区分 `known/unknown/not_applicable`。未给出的事实是未知，不等于“不支持”；不同来源冲突不能自动选对推荐有利的数值。
- `catalog_version` 标识SKU可见事实快照的版本，不冒充厂商硬件版本，也不复用文档revision_id。规格、图片或资料关联的可见变更须纳入其更新规则。

## 3. 首批数据策略

候选为已有三份设备手册，参考 `deploy/demo-manual-import-20261205.md`。该文件记录历史导入和演示映射，不证明本轮数据在线可读。

先整理Tenda AC10 V4.0一条完整记录，再补ASUS、Lenovo。每项规格留官方来源及定位；型号系列可选配置不归属于所有SKU。保留历史商城名称，目录可用准确型号名展示，但不能反向覆盖交易名称。

对比首期只对同类、属性定义可对齐的SKU开放。跨类可并存于清单，但不生成“谁更优”的对比。30–60 SKU、10–20份资料是后续目标，不是 M2 必须填满的假数据指标。

M2 可使用经批准的本地人工数据清单；导入／修改是运维行为，另行授权执行，不新增无身份后台编辑接口，不自动扫描PDF或重跑向量化。原件继续留本机。

## 4. API 契约草案

| 路径（均加 `/api/v1`） | 用途 |
|---|---|
| `GET /catalog/categories` | 有界类目与可用筛选属性 |
| `GET /catalog/skus` | 关键词、类目、规格、固定排序及分页 |
| `GET /catalog/skus/{sku_id}` | 详情、规格、来源、目录版本 |
| `GET /catalog/skus/{sku_id}/documents` | 资料元信息、适用状态与可信厂商链接，不返回原件文件 |

商品对比可先复用最多4个详情读取并合并同请求Promise，不额外造模型或对比计算API。若后续确有一致快照需求，再评审批量读取接口。

列表拟返回 `items,total,limit,offset`；每项至少包含SKU标识、名称、品牌、型号、目录版本、已知规格摘要和数据来源标识。缺图／缺资料明确返回缺失状态。字段大小写、分页上限和排序枚举必须在 M2 schemas 中统一冻结。

筛选通过可验证的结构表达传给API，不能拼SQL片段：类目属性白名单、支持的操作符、规范单位及有界条件数。服务端按属性类型解析；无效条件明确422，不静默忽略为“全量结果”。初稿分页20条、最大100条，关键词最长200字符、规格条件最多10条，均需M2确认。

URL Query是筛选和页码的真源。筛选变更重置分页、替换旧读取控制器；迟到响应不能覆盖新筛选。基础搜索不隐含创建Run、访问向量库或调用LLM。

## 5. 权限与资料

目录读取沿用当前身份入口，不开放匿名API。旧订单授权不会因为知道catalog SKU而放宽。客户端提交的SKU只能定位目录对象，不能证明其属于某笔订单。

详情资料可展示来源和受限状态。厂商链接仅来自已审核目录配置，限定HTTPS和允许的官方域名；不接受模型给出的任意URL。现有本机原件API依旧要求本人Run引用，见 [02 ADR-006](02-product-architecture.md)。

M2须同步 FastAPI路由、应用注入、前端API、Cloudflare／origin共用白名单和相关缓存分类。只读目录可以有短期私有缓存，但身份拒绝、404、受限资料、任务和SSE不能因此公共缓存。
