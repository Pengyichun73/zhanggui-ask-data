# 掌柜智元：统一服务领域与只读闭环设计

日期：2026-12-05（Asia/Hong_Kong）

状态：设计基线；首版实现、迁移与验证记录见仓库 deploy/unified-service-validation.md。本文件中的未实现扩展仍为提案。

配套契约：[统一服务能力契约 v1](../../design/unified-service-contract-v1.md)

## 1. 产品目标与本期边界

面向设备销售与售后支持团队，围绕一件客户服务问题，在同一会话中完成订单与物流查询、产品资料检索、排查引导和售后资格说明。知识、客服流程和问数是共同服务该产品的能力。

本期设计确定四项内容：业务对象关系、服务状态、能力输入输出契约，以及一条完整的只读场景。新增对象、字段和路径均为设计提案，不代表现有实体已经改变。

- 业务库只读；允许未来实现写入平台会话、执行记录、服务问题和审计记录。
- 不提交退款、退货、换货、取消或改址；不将资格检查表述为售后已受理。
- 不新增完整 CRM、派工、备件或现场维修系统；设备资产与处理工单仅预留概念边界。
- 不使用 GraphRAG，不新增数据库或消息中间件。沿用 MySQL、Milvus、Elasticsearch 和现有 Worker。
- PDF 原文件与解析缓存继续留在本机。本设计不触发入库或重新生成向量。
- 保留现有专业能力接口。完成适配前，不移除旧入口或宣称统一调度已经可用。

## 2. 已核实的现状与缺口

| 证据位置（仓库相对路径） | 当前事实 | 对统一设计的影响 |
| --- | --- | --- |
| `backend/src/zhanggui/capabilities/bootstrap.py`、`registry.py` | 注册知识、问数、客服三个执行器；`orchestration.auto` 有声明、无注册 | 需要真正的协调执行器，不能只修改导航名称 |
| `backend/src/zhanggui/storage/models.py` | 存在 Session、Run、Message、Event、Flow checkpoint，没有独立 Case | 服务问题的生命周期不能寄存在 Run 的完成状态中 |
| `backend/src/zhanggui/api/schemas.py` | 严格拒绝未知字段；创建 Run 使用 query、mode、artifact_ids、idempotency_key | 新 case 字段需要显式修改 DTO；当前直接发送会被拒绝 |
| `backend/src/zhanggui/storage/repository.py` | 会话串行提交；继续输入创建新 Run，旧 waiting_input Run 被消费为 completed | 一件问题跨多个 Run，completed 不等于问题已解决 |
| `backend/src/zhanggui/service/flow_executor.py`、`actions.py` | Flow 可恢复；初始客户使用配置中的演示客户；写动作拒绝执行 | 统一场景必须先建立可信业务客户范围，不能沿用隐式演示身份 |
| `backend/migrations/0003_customer_schema.sql` | 订单明细有 order_detail_id、sku_id；sku_info 没有独立产品型号或设备序列号字段 | 不把 sku_name 当作型号或设备资产主键 |
| `backend/src/zhanggui/service/repository.py` | get_order 返回商品名称、数量、金额，未返回明细 ID、SKU ID | 需扩展只读投影才能选择商品、建立精确映射；旧字段保持兼容 |
| `backend/src/zhanggui/knowledge/capability.py`、`repository.py` | 知识执行器自己生成答案；已发布版本与旧集合均可能参与检索 | 统一服务需抽出检索阶段，并限制到已确认的资料版本 |
| `backend/src/zhanggui/service/actions.py` | 资格检查可能回退 create_time，日期缺失也可能给出通过文案 | 不能未经审查把旧结果作为正式保修承诺 |
| `frontend/src/App.vue`、`types.ts` | 技术模式入口并列，结果块已可复用 | 新工作台合并提问入口，沿用基础块并补服务状态展示 |

本文件引用前轮已阅读的智齿文档作为产品参考，不将厂商参数或认证机制直接复制为本项目协议。

## 3. 业务对象与关系

### 3.1 对象定义

| 对象 | 语义与来源 | 首版处理 |
| --- | --- | --- |
| Actor | 当前经过认证的平台操作者，已有 owner_id | 继续作为平台资源所有者与访问边界 |
| CustomerRef | 业务客户引用，首版指向 ecs.user_info.user_id | 显式授权绑定，不等同于 Actor |
| Order / OrderLine | 业务库订单与明细 | 保留原始结构，引用来源库和原始 ID |
| ProductModel | 稳定的产品型号语义 | 新增最小映射目录；只有 SKU 不足以确认型号 |
| Asset | 某客户持有的具体设备 | 首版不建，不能由订单数量自动推导具体设备 |
| ServiceCase | 一件需要持续跟踪的咨询或服务问题 | 新增平台聚合，不等同于售后申请或派工单 |
| Session | 一段对话，已有平台会话 | 首版 Case 与 Session 一对一；多轮通过多个 Run 继续 |
| Run | 一次执行或一次继续输入处理 | 同一 Case 可有多个 Run |
| Interaction | 等待用户回答的一次交互 | 全局唯一 ID，加版本；有效状态由平台管理 |
| KnowledgeDocument / Revision | 文档与处理发布版本 | 复用已有入库对象；保留文档版本与产品适用性区别 |
| Evidence | 本轮实际采用的文档片段或规则依据 | 随执行结果保存引用快照，不复制 PDF |
| WorkOrder | 需要人员实际执行的工作 | 首版不建，不把 needs_review 表述为已派单 |

### 3.2 关系图（目标模型）

```mermaid
erDiagram
    ACTOR ||--o{ CUSTOMER_GRANT : authorizes
    CUSTOMER_REF ||--o{ CUSTOMER_GRANT : permits
    CUSTOMER_REF ||--o{ ORDER : owns
    ORDER ||--o{ ORDER_LINE : contains
    ORDER_LINE }o--o| SKU_MODEL_MAPPING : references
    PRODUCT_MODEL ||--o{ SKU_MODEL_MAPPING : identifies
    PRODUCT_MODEL ||--o{ KNOWLEDGE_APPLICABILITY : scopes
    KNOWLEDGE_REVISION ||--o{ KNOWLEDGE_APPLICABILITY : documents
    ACTOR ||--o{ SERVICE_CASE : owns
    CUSTOMER_REF |o--o{ SERVICE_CASE : concerns
    SERVICE_CASE ||--|| SESSION : continues_in
    SESSION ||--o{ RUN : executes
    RUN ||--o{ INTERACTION : requests
    RUN ||--o{ EVIDENCE : retains
```

关系图中的 CUSTOMER_REF、ORDER 等可由外部只读引用表达，不要求复制业务库表。可选关系表示通用产品咨询可以尚无客户或订单，不表示允许查询任意客户订单。

### 3.3 最小新增持久化提案

所有新增记录位于平台数据域，下面仅确定逻辑键与用途，长度、DDL、迁移编号在实现阶段明确。

| 记录 | 最小内容 | 约束 |
| --- | --- | --- |
| 客户访问授权 | owner_id、source_system、customer_id、授权状态 | 同一操作者与同一来源客户只有一条有效绑定；普通用户不能自授范围 |
| 产品型号目录 | product_id、展示名称、型号标识 | product_id 是新目录标识，不替换旧 SKU ID |
| SKU→型号映射 | source_system、sku_id、product_id、映射依据、审核状态 | 首版只允许一个已确认目标；不确定映射不参与自动检索 |
| 资料适用映射 | product_id、document_id、revision_id、适用说明、审核状态 | 必须对应可访问且仍发布的版本；文件重导产生新版本后重新确认 |
| 服务问题 | case_id、owner_id、customer_ref（可空）、问题摘要、status、version、关联订单/明细/产品引用 | 只存必要关联；具体设备资产可空；不存整份客户档案 |
| Case↔Session 关联 | case_id、session_id | 两侧均唯一；旧专业会话可以没有 Case；首版不跨 Session 恢复 |
| Case 变更记录 | case_id、version、前后状态、原因、actor/run 引用、发生时间 | 每个版本唯一；与 Case 更新同事务 |
| 协调进度 | case_id、目标、已完成步骤、依赖结果引用、待处理交互、计划版本 | 保存平台状态，不放入业务交易表 |

映射的初次配置属于后续实施准备；不扫描字符串后自动写入“已确认”。不按同名 ID 关联 zg_dw 与 ecs。

### 3.4 权限和资料范围

1. owner_id 由现有认证依赖取得，客户端不能覆盖。
2. 业务工具执行前，从服务端授权记录解析 CustomerRef，再使用 `order_id + user_id` 条件检查归属。
3. 操作者可以是工作人员，不必是订单购买人；首版明确采用逐操作者客户授权，不隐含全企业可见。
4. 演示客户必须是显式 demo 绑定，并在界面标注；线上缺少绑定时停止业务查询，不能回退默认客户。
5. 选择多个订单商品中的某一项后，以明细 ID→SKU→已确认型号→资料适用版本确定检索范围。
6. 无映射时可以进行明确标注的通用资料咨询，但不声称文档适用于所选订单商品；通用咨询也需遵守文档访问范围。
7. 资料适用范围为空时，不得将空数组解释为“全库检索”。语义相似度不能证明业务适用性或访问权限。

## 4. 统一服务状态

### 4.1 三类状态分开保存

| 状态层 | 含义 | 示例 |
| --- | --- | --- |
| Case.status | 这件问题目前处于什么业务阶段 | 已答复、待补充、待核查 |
| Run.status | 这次计算执行到哪里 | queued、running、waiting_input、completed、failed、cancelling、cancelled、interrupted |
| Flow checkpoint | 确定性流程的节点与槽位 | 当前收集订单、流程版本、等待恢复点 |

Run 状态沿用当前协议。waiting_input 会结束该 Run 的 SSE 订阅，但问题和流程仍可继续。前端消费 input.consumed 后追踪 continuation_run_id；不能等待旧 Run 再发 run.completed。

### 4.2 Case.status 枚举（新增）

| 值 | 页面文案 | 定义 |
| --- | --- | --- |
| open | 处理中 | 问题已建立，尚无完整答复或正在继续处理 |
| waiting_input | 待补充 | 存在一条当前有效的用户交互；不占 Worker 执行租约 |
| answered | 已答复，待确认 | 已提供本次问题的答复；尚未得到用户明确的解决确认 |
| needs_review | 待核查 | 缺资料、规则输入不完整或依赖不可用，当前无法完成目标；不代表人工已接单 |
| resolved | 已确认解决 | 有权操作者显式确认当前问题已解决，并留存确认记录 |
| closed | 已关闭 | 问题不再继续；必须保存关闭原因，关闭不自动代表解决 |

```mermaid
stateDiagram-v2
    [*] --> open: 创建服务问题
    open --> waiting_input: 需要选择或补充
    waiting_input --> open: 有效输入已接受
    open --> answered: 本轮目标均有答复
    open --> needs_review: 关键依据缺失或执行失败
    answered --> open: 用户继续同一问题
    answered --> resolved: 用户明确确认解决
    answered --> needs_review: 用户反馈仍未解决且无法继续
    needs_review --> open: 明确恢复处理
    resolved --> closed: 明确归档
    open --> closed: 用户结束跟进
    waiting_input --> closed: 用户结束跟进
    answered --> closed: 用户结束跟进
    needs_review --> closed: 用户结束跟进
```

首版不重新打开 closed Case；新问题新建 Case，并可保存前序引用。answered 可以直接关闭，但关闭原因不能记为 resolved。resolved 归档后保留原解决确认。

### 4.3 转换条件与并发规则

- 创建 Case 后，只有成功进入执行队列才显示“已提交”；显示处理中时同时展示当前 Run 状态。
- `run.completed` 只更新执行结果。协调器根据所有请求目标的结果更新 Case；关键目标未完成时进入 needs_review，而不是 answered。
- `run.failed` / 非用户主动取消的中断：保存诊断码，Case 转 needs_review。对用户不暴露秘密、原始 SQL 异常或完整内部日志。
- 取消一次 Run 与关闭 Case 分开。取消单次执行后 Case 回到可继续处理状态；前端不显示正在执行。关闭 Case 要显式说明关闭原因。
- 当 Run 正在运行时，关闭操作返回 CASE_BUSY，先取消并等待执行终态，再提交关闭；不能在仍可提交结果时直接关闭。
- waiting_input 超时不自行产生答案或解决状态。首版无默认交互 TTL；由消费、放弃、范围变更、流程版本变更或关闭显式失效。
- 同一 Case 只允许一个活动 Run。沿用 Session 锁并增加 Case 级并发检查，多标签页通过同一 Session 继续，不能创建另一 Session 绕过限制。
- Case.version 与 Session.version、interaction_version 各管自己的资源，禁止互换。Case 状态、关联对象或待处理交互改变时递增；纯进度事件不递增。
- 恢复交互时校验 owner、Case、Session、待处理 Run、交互版本及 Flow 修订；再次查询订单归属。改变产品或客户后，旧选项与旧证据均失效。
- 首版只允许一个阻塞交互。插问由独立只读子步骤处理，不能覆盖原 pending_input；暂不实现跨业务任务的任意嵌套栈。
- 平台状态、结果、最终消息与事件写入同一个数据库事务，使用 Worker attempt/租约 fencing 防止迟到执行覆盖。
- Checkpointer 与平台事务不是天然一个事务。为每次恢复保存 continuation_run_id；重试先检查 checkpoint 和已持久化步骤结果，避免重复消费输入或重放副作用。

## 5. 协调层与能力职责

```mermaid
flowchart TD
    UI[统一服务工作台] --> API[既有会话与执行 API]
    API --> STORE[(平台 Case / Run / Event)]
    STORE --> WORKER[既有 Worker]
    WORKER --> COORD[统一服务协调器]
    COORD --> SCOPE[身份与业务范围解析]
    SCOPE --> FLOW[Flow 补槽与恢复]
    FLOW --> READ[订单 / 物流 / 资格只读能力]
    FLOW --> RETRIEVE[限定资料版本的知识检索]
    READ --> COMPOSE[事实与证据校核及统一答复]
    RETRIEVE --> COMPOSE
    COMPOSE --> STORE
    STORE --> SSE[既有 SSE 与快照读取]
    SSE --> UI
```

### 5.1 路由顺序

1. 校验身份和 Case 归属。
2. 存在有效 pending interaction 时优先处理确定性恢复；自然语言不能修改其服务端参数。
3. 从新请求识别目标；缺少业务对象时先澄清；已知简单查询直接执行对应工具。
4. 建立有界步骤计划。首版场景使用预定义的只读步骤组合，不开放任意递归 Agent。
5. 各能力返回事实或证据；协调器核对来源和范围后，保存一份最终回复。
6. 模型不得改变订单事实、资格规则输出或自行生成未查询到的引用。

### 5.2 保留与重构

| 当前实现 | 实现方向 |
| --- | --- |
| KnowledgeExecutor 检索后自行生成答案 | 抽出知识检索服务供协调器直接调用；独立 knowledge.query 继续复用该服务保持兼容 |
| CustomerFlowExecutor 返回块与槽位 | 抽出结构化只读结果；Flow 继续负责受控选择与中断恢复；统一协调器不反向解析中文文案 |
| AnalyticsExecutor | 保留独立问数；后续接服务分析视图与明确指标定义，本场景不调用任意 SQL |
| orchestration.auto | 实际注册统一协调执行器；依赖未就绪时不宣告 available |
| 全局按 mode 区分输入续接 | 增加协调器的恢复支持和 pending_context；客服专用 actions 保留兼容适配 |

已知接口衔接项：当前 create_input_run 只允许三个专业 capability；actions 又固定启动 customer_service.turn；通用 abandon 路径的仓储分支只允许知识或问数。实现 auto 时必须同步改造恢复、放弃和关闭时的交互失效路由，不能只注册一个新执行器。新的通用交互优先使用 `/inputs`，旧 `/actions` 继续支持原客服流程。

首版继续使用当前 Session 作为 checkpoint thread_id，不改变已挂起旧流程的寻址方式。协调计划单独记录 Case 关联与 Flow 修订。未来若支持一件问题跨会话恢复，必须另行设计 checkpoint 迁移与隔离，不能仅将 thread_id 换成 case_id。

## 6. 完整只读场景：设备联网问题咨询

### 6.1 场景定义

用户目标：“查一下我买的设备是否送达，告诉我联网故障如何排查，以及现在是否符合售后条件。”

完成目标：确认订单与具体商品，返回已记录的物流事实、对应资料中的排查依据、范围明确的售后资格说明。问题是否真正排除，等待用户反馈。

### 6.2 准备条件

- 为一个授权操作者配置明确的业务客户绑定。
- 选取业务库中真实存在且归属明确的一笔订单、一条订单明细与 SKU。
- 确认该 SKU 的具体型号与一份已发布资料相符，并建立审核后的映射。
- 若现有样例订单与手册没有一致关系，先以独立的合成演示夹具准备一致数据；不得改写原样例假装匹配。本轮不创建夹具或导入数据。
- 资格规则先登记规则修订及输入要求。现有函数不自动升级为正式保修规则。
- 无法满足映射前提时，可以验证独立能力，但不能把它记录为完整产品闭环已打通。

### 6.3 正常时序

| 步骤 | 服务端动作 | 页面与状态 | 保存的依据 |
| --- | --- | --- | --- |
| 1 | 创建 Session、Case；提交 auto Run | Case=open；Run=queued/running | owner、Case/Session 关联、原始问题 |
| 2 | 解析授权客户；列出其可见订单 | 多笔候选时 Case=waiting_input | 有效交互 ID、版本、候选实体引用 |
| 3 | 用户选择订单，重新验证归属；有多条明细时再收集商品选择 | 原交互被消费，新 Run 继续；必要时再次 waiting_input | continuation_run_id、order_detail_id、sku_id |
| 4 | 解析已确认型号与适用资料版本 | 展示确认的型号与资料范围 | SKU→型号→revision 映射依据 |
| 5 | 查询物流与订单状态 | 展示数据库记录；无记录明确说明 | 查询时间、订单与物流引用 |
| 6 | 在适用发布版本内检索联网问题 | 有依据才生成排查建议 | revision_id、chunk_id、可用页码和原文片段 |
| 7 | 用规则检查资格 | 展示 eligible / ineligible / undetermined 及原因 | rule_version、实际输入与求值时间 |
| 8 | 合并结构化事实与证据，输出一份答复 | 目标均已答复时 Case=answered；Run=completed | 最终块、步骤结果引用、Case 版本与事件 |
| 9 | 用户明确确认本次问题已解决 | Case=resolved | 确认人、时间与对应答复 Run |

步骤 5—7 在依赖满足后可以并行，但每个数据库调用使用独立会话；模型与向量调用采用现有并发限制。不为展示“多个 Agent”增加无意义调用。

### 6.4 资格输出的业务边界

- 首版仍是“按已配置售后规则作出的检查”，不是 Warranty 对象，也不是维修或赔付承诺。
- 当前规则使用订单状态、日期和配置窗口；正式输出前需复核日期语义，不能把购买时间、发货时间和签收时间混用。
- 目标契约中缺少必需时间或无法解释状态时返回 undetermined，带缺失输入说明。
- 对“缺日期也返回符合”的旧行为，只在统一能力适配中显式收紧，不偷偷改写旧规则；上线前将其列为行为变更。
- 显示“未提交售后”，写入类按钮保持未开放。用户要求写入时返回 ACTION_NOT_IMPLEMENTED。

### 6.5 异常与部分结果

| 情况 | 行为 | Case 状态 |
| --- | --- | --- |
| 没有可信客户绑定 | 请求配置/选择已授权身份；不展示默认演示订单 | waiting_input 或 needs_review，取决于是否存在可选授权 |
| 订单不存在或不属于当前范围 | 统一返回资源不可用，不泄漏是否存在他人订单 | waiting_input（可重新选）或 needs_review |
| 无型号或资料映射 | 明确无法给出该订单商品的专属排查建议；允许选择通用咨询 | waiting_input 或 needs_review |
| 资料有映射但无支持片段 | 返回 insufficient_evidence，不泛化生成排查结论 | needs_review |
| Milvus / embedding / 业务库不可用 | 仅保留成功步骤的事实，明确未完成目标 | needs_review |
| 规则输入缺失 | 资格 undetermined，不扩大承诺 | needs_review |
| 资格明确不符合 | 解释实际规则结果，不属于技术执行失败 | 其他目标完成时 answered |
| 物流无记录 | 说明当前查不到，不能推断未发货或已签收 | 其他目标完成且已回答此查询时 answered |
| 旧卡片、流程修订变化 | 返回现有 STALE_INPUT / STALE_ACTION；重新获取快照 | 维持有效当前状态，不恢复旧交互 |
| Worker 在读取后退出 | 有界重试读取；复用已保存步骤，重新校验可变事实和权限 | 恢复后继续；失败耗尽转 needs_review |

无证据与服务异常是不同结果。部分成功可以结束 Run，但回复必须列出未完成目标；不能在模型文本中掩盖它们。

## 7. 前端呈现和分析口径

- 服务工作台使用同一个输入框，顶部展示 Case 状态与当前业务对象；底层技术能力仅在执行详情展示。
- 订单卡片、补充输入和引用继续使用已有结果块；“执行完成”“已答复”“已确认解决”分别显示。
- 选择商品后展示型号来源；通用资料咨询有明确提示，不显示已匹配订单的标签。
- 服务记录以 Case 汇总多个 Run；执行日志保留 Run 视角，不能把记录数直接当服务量。
- 当前没有人工承接系统，needs_review 只展示待核查原因与可继续操作，不显示“客服已接入”。
- 首版分析定义：Case 创建量、answered 数量、显式解决确认数量、needs_review 原因分布、能力失败量、等待输入时长。各指标明确分母与时间范围，不把沉默推断为解决。
- 客户业务数据访问与运营聚合访问分别授权；不能允许普通服务用户经 Text2SQL 绕过客户范围。
- 后续页面设计按 Stitch → Figma → 前端顺序；本轮只确定业务与交互状态，不生成页面或发布。

## 8. 实施顺序与完成条件

| 阶段 | 实施内容 | 可审查的完成条件 |
| --- | --- | --- |
| P0 | 身份绑定、明细 ID 投影、产品与文档映射、规则定义 | 一条订单商品有可证明的资料与身份范围；原业务实体不变 |
| P1 | Case 存储、状态转换、版本与协调进度 | Case 生命周期独立于 Run；并发提交不会覆盖交互 |
| P2 | 结构化能力适配、知识检索拆分、统一协调执行器 | 不解析自然语言结果；auto 的输入恢复与错误处理都有路由 |
| P3 | 统一工作台与服务记录 | 同一问题只有一份最终答复，保留专业能力旧入口兼容 |
| P4 | 授权后的场景验收与服务分析 | 按真实数据与执行证据证明闭环；不预先声称成功率 |

场景验收清单仅供后续授权使用：多订单/多商品选择、越权对象、资料不匹配、无证据、缺日期、依赖中断、旧交互、重复提交、Worker 恢复、继续追问和解决确认。本轮不生成或运行测试。

## 9. 架构决策记录

### ADR-US-001：模块化单体与统一协调层

状态：Proposed。

决策：继续同仓 FastAPI + Worker，专业能力通过内部 Python 服务调用；统一协调器负责目标、范围和最终消息。

备选：四个服务由网关拼接；把全部节点合并成一张大图。前者保留上下文分裂，后者增加状态耦合，均不采用。

收益：复用现有部署和执行设施。代价：需要拆出结构化专业接口并适配恢复路由；不能只组合现有中文回答。

### ADR-US-002：Case 与 Run 分离

状态：Proposed。

决策：新增最小 Case 聚合和变更记录，Run 保持执行语义，Session 保持对话语义。

备选：把所有状态放在 session.state_json，或用最新 Run 代表业务进度。前者缺少稳定问题标识与版本边界，后者不能表达跨轮解决确认。

收益：问题可持续跟踪，统计口径明确。代价：增加平台迁移、Case 级并发和状态投影；首版采用 Case 与 Session 一对一控制复杂度。

### ADR-US-003：显式映射与证据范围

状态：Proposed。

决策：授权客户、SKU 型号和文档适用版本均显式关联，空范围拒绝业务专属知识检索。

备选：按名称相似度自动认定关联。该方式可作为待审核候选，但不能进入已确认范围。

收益：回答有业务适用依据，不泄漏其他订单。代价：首次演示需要少量可靠映射，无法直接把现有所有数据当同一业务集。

### ADR-US-004：结构化结果与单一答复

状态：Proposed。

决策：专业能力提供事实、证据、规则结果和交互需求，协调器统一生成最终答复；普通 SQL 不参与订单授权与资格判断。

备选：多个 Agent 分别生成答案，再让主模型总结。该方式增加事实漂移、成本和来源追踪难度。

收益：可审查来源与部分失败。代价：需在能力层拆出结构化服务，旧独立聊天通过适配器保留兼容。

## 10. 参考资料

- [智齿 AI Agent](https://developers.zhichi.com/pages/eb5065/)：接待、任务流程与业务接口共同构成服务链。
- [企业接口节点](https://developers.zhichi.com/pages/97e492/)：业务事实通过受控接口进入回答链。
- [按钮消息](https://developers.zhichi.com/pages/1e9709/)与[卡片消息](https://developers.zhichi.com/pages/08106c/)：交互必须携带原流程上下文。
- [知识中心](https://developers.zhichi.com/pages/dfa781/)：机器人与人工服务共享知识素材。
- [接待记录](https://developers.zhichi.com/pages/e5d534/)：已答复、确认解决与推断解决不能混为一谈。
- [工单概览](https://developers.zhichi.com/pages/950d8a/)：服务问题在对话之外持续承接。

以上参考用于设计思想；本项目不引入智齿运行时依赖或其认证凭据。
