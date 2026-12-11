# D2 双端只读台账与本人订单

日期：2026-12-10。基于 D1 未提交的权限底座增量实现；不启动服务、不迁移、不授角色、不运行测试、不提交或发布。

## 1. 真实数据边界

依据 `backend/migrations/0003_customer_schema.sql`、客服只读仓储及当前目录 ORM：

| 来源 | 本轮使用 | 明确不推断 |
| --- | --- | --- |
| `user_info` | 仅 `user_id`；响应提供 owner 隔离的摘要引用 | 网站账号、邮箱、姓名、电话、封禁状态 |
| `order_info`、`order_detail` | owner 授权客户的订单与订单行、数量、状态、创建时间 | 默认客户1001、真实购买型号、跨客户可见性 |
| `order_logistics`、`logistics` | 订单—物流联合主键、创建/签收时间、退换类别 | 物流精确分配到商品、实时运输轨迹、物流公司/运单号 |
| `catalog_skus`、`catalog_products` | SKU、名称、品牌、型号、目录版本 | 销量、库存、价格、线上索引同步状态 |

原始轨迹字段可能包含自由文本，本轮不读取、不向客户端或模型传递。时间按源库无时区时间展示，不添加 `Z`、不自动换算时区。真实记录数、源库当前索引和时区需 D4 联调核实，本轮没有连接数据库。

## 2. 接口契约

新增 GET 均在 `/api/v1` 下，公网仍经 `/backend/api/v1`。统一参数为 `limit=50`（1–100）、可选 `cursor`（最多1024字符）、可选 `exact`（完整编号，最多64位字母/数字/下划线/短横线）。按订单读取物流的接口不接受筛选，订单路径参数最多50位。

统一响应 `items / next_cursor`，无总数和虚构页码。响应字段由独立 Pydantic 模型明确声明；前端校验字段、分页格式与重复记录，不把响应中的未知值转换成成功状态。

| 路径 | 权限/范围 | 每条记录字段 | 升序唯一排序 |
| --- | --- | --- | --- |
| `/admin/express` | `express.read`，exact=订单编号 | order_id、logistics_id、create_time、delivered_time、logistics_category | order_id、logistics_id |
| `/admin/users` | `customers.read`，exact=源客户编号 | customer_reference（owner＋源客户编号的SHA256摘要） | user_id |
| `/admin/products` | `catalog.read`，exact=SKU编号 | sku_id、name、brand、model_code、catalog_version | sku_id |
| `/me/order-lines` | 当前 owner 的 active ECS 客户授权，exact=订单编号 | order_id、order_detail_id、sku_name、sku_count、order_status、create_time、logistics_count、signed_count | order_id、order_detail_id |
| `/me/orders/{order_id}/logistics` | 当前 owner 客户授权＋订单归属 | 与管理物流记录相同 | order_id、logistics_id |

`next_cursor` 是位置与 owner/筛选/固定排序类型/limit/客户授权集合摘要的 Base64URL 编码。它不是签名凭证或加密容器，位置可被修改，但 SQL 参数绑定和每次独立授权不因此放宽。不得在其中放入姓名、电话、地址、邮箱或认证信息。业务客户行默认展示摘要；游标仍包含源客户编号作为翻页位置，不声称匿名化或不可逆隐藏全部编号。它不支持跨 owner 或变更条件后沿用；条件变化应清空游标。

每页读取 `limit+1` 判断下一页，无 OFFSET。管理请求前检查权限，数据读取后再查当前数据库角色；本人订单读取前后核对客户授权集合，超100个授权拒绝，不截断后继续。无授权返回空订单；他人/不存在的订单物流统一404。不能保证对方收到响应时授权永不变化，也不追溯撤回已显示内容。

## 3. 角色增量与查询索引

- 平台管理员增加 `express.read / customers.read / catalog.read`。
- 商品管理员增加 `catalog.read`，不获得客户或物流权限。
- 新增 `operations_reader`：仅后台入口和上述三类读取，无商品/知识写权限、无审计权限。
- 知识管理员、审计角色原能力不变；角色维护 CLI 的固定可选值随权限表更新，没有自动授角色。
- `ADMIN_GOVERNANCE_ENABLED=false` 保持不变。三类新管理读取不回退环境 owner 白名单。

按静态 DDL，`order_logistics(order_id, logistics_id)`、`user_info(user_id)`、`catalog_skus(id)` 已有主键；本人订单沿 `order_info(user_id)` 和 `order_detail(order_id)` 关联，InnoDB 二级索引包含主键。此次没有为了凑迁移编号新建重复索引，也没有修改0012或执行交易库DDL。多客户授权可能仍需排序，物流计数是单页订单的相关子查询；实际扫描范围和性能必须在 D4 用真实 EXPLAIN 和有界请求确认。

## 4. 前端与权限体验

- 用户入口：`#/orders`，逐订单行展示；点「查看订单物流」进入 `#/orders?order=...`。不承诺包裹与商品的一对一关系。
- 管理入口：`#/admin`、`#/admin/express`、`#/admin/users`、`#/admin/products`。
- 管理模块导航复用 `AdminModuleNavigation`，按独立权限显示；直接地址依然由API授权，不依赖隐藏按钮。
- 复用现有 `WorkspaceLayout`、TopNavigation、五主题、紫色原图Logo、横滑表格与原工作台回退。不改变SSE、取消、渐显或已有offset目录接口。
- 管理/订单页不挂目录Copilot；右栏说明本轮只读，不向模型发送台账资料，不提供假审批或调数入口。
- 用 `useCatalogRead` 取消旧读取、清空旧数据并忽略迟到结果；GET沿用30秒超时。筛选重置游标、回退保存已访问游标、重读第一页清空历史位置。空态、无权限、后台关闭、依赖不可用和重读均有真实状态。
- 表格局部横滑可键盘聚焦；分页不放入宽表格，过滤栏允许换行。保留系统 reduced-motion 与焦点规则；没有本轮浏览器验收证据。

## 5. 设计进度与剩余门禁

Stitch 已在原项目 `820785472956709728` 生成桌面 `2a57976d91c84d3a8f2db691af17e5e4`、手机 `8a0b01287e844214a720bb2179a1b583`。HTML已读取，桌面PNG已查看；未采纳提案中的第二个物流筛选、伪状态「无退货/整单退回/部分拒收」、新侧栏及空白AI输入框。样例数据不进入应用。

Figma 当前官方连接返回 `UNAUTHORIZED / requires reauthentication`。没有转用其他身份、复制新文件或宣称同步成功。**D2整体设计门禁尚未完成**：本轮页面仅在现有已批准容器中接入只读表与导航，不实施新管理侧栏/页面骨架。重新连接Figma后，复用原文件的现有组件和变量完成可编辑设计与readback，再决定是否替换现有模块导航为侧栏。详见 `design/dual-workbench-d2/manifest.json`。

## 6. 实际静态结果与下一轮

- 9个相关Python文件AST解析；临时FastAPI生成7条D1/D2路径的OpenAPI，无数据库连接。
- `vue-tsc --noEmit` 与 Vite生产构建通过（793模块）；Node routes语法检查、diff空白检查通过。Git提示原仓库LF/CRLF转换，不是构建错误。
- 未生成/修改/运行测试；未启动容器或服务器；未迁移、查询业务库、写入角色、调用模型、提交推送或部署。

D3可以基于现有权限推进平台内白名单提案与人工确认；本轮的台账客户/物流读取不能用作自动开放ECS写入的依据。D4再按授权补齐真实身份、深页、撤权、参数边界、浏览器与性能验收。
