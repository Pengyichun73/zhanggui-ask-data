# 掌柜智元：统一服务能力契约 v1

日期：2026-12-05

状态：首版契约设计；已实现范围与实际验证见仓库 deploy/unified-service-validation.md，未实现部分仍按后续提案处理。

主设计：[统一服务领域与只读闭环](../superpowers/specs/2026-12-05-zhanggui-unified-service-design.md)

## 1. 契约层级

本契约确定接口设计，不修改现有 DTO、实体或数据库。

| 层级 | 消费方 | 内容 |
| --- | --- | --- |
| InternalCapabilityRequest / Result | 协调器与专业能力 | 结构化事实、证据、规则与交互需求 |
| Worker 执行器结果 | RunWorker | 继续使用 dict；等待时 status=awaiting_input |
| PublicRunResult | 前端 | 既有 blocks，加 service_case、warnings 和结构化结果摘要 |
| SSE packet | 前端事件消费者 | 维持 run_id、sequence、type、step_id、payload |

内部能力的 status 不等同于 Worker 顶层 status 或 Run.status。禁止把内部 succeeded 直接写为 Case=resolved。

## 2. 标识与版本

| 字段 | 语义与可信来源 |
| --- | --- |
| owner_id | 认证依赖产生，不接受模型或客户端覆盖 |
| case_id / case_version | 服务问题标识与业务并发版本，新增 |
| session_id / session.version | 既有会话标识与会话版本 |
| run_id / attempt | 既有执行标识与租约尝试号 |
| step_id | 同一个协调计划内的稳定步骤标识，重试复用 |
| interaction_id / interaction_version | 平台分配的待处理交互；不是任意业务 ID |
| flow_revision / checkpoint_id | 已挂起流程修订与恢复位置；只存服务端 |
| source_system / source_id | 指向原业务系统实体，不能把不同库相同 ID 当成同一个对象 |
| document_id / revision_id / chunk_id | 文档、实际检索版本与证据片段；不能互换 |
| rule_version | 实际执行规则实现及有效配置的修订标识，不由模型填写 |

幂等键按 owner 隔离。新增统一路径按资源、操作与规范化请求摘要比较：同键同请求返回原 Run；同键不同内容返回 IDEMPOTENCY_CONFLICT。当前仓储主要比较 session_id，实施时需显式补齐请求一致性检查。

## 3. 内部输入契约

以下 JSON 使用合成标识说明结构，不能当作可直接发送给当前 API 的请求。

```json
{
  "schema_version": "service-capability.v1",
  "capability_id": "business.logistics.get",
  "case_id": "case-example",
  "step_id": "read-logistics",
  "query": "查询这笔订单的已记录物流信息",
  "scope": {
    "customer_ref": {"source_system": "ecs", "source_id": "customer-example"},
    "order_ref": {"source_system": "ecs", "source_id": "order-example"},
    "order_line_ref": null,
    "product_id": null,
    "document_revision_ids": []
  },
  "parameters": {}
}
```

- schema_version、capability_id、case_id、step_id、query、scope、parameters 必填；未使用的 scope 引用为 null，资料版本列表为数组。
- scope 由服务端验证后生成，不能直接信任请求体或模型建议值。
- owner、run、attempt、deadline、取消信号和调用观察上下文通过服务端执行上下文传递，不复制到模型提示词。
- parameters 按能力分别声明，拒绝额外字段；不接受连接串、任意表名、SQL 或 checkpoint 覆盖。
- document_revision_ids=[] 对知识检索表示无授权检索范围；业务工具可以不使用该列表。
- 通用产品咨询仍需由服务端确定可用资料版本，不能通过 product_id=null 绕过范围限制。

## 4. 内部结果契约

每次返回含 schema_version、capability_id、step_id、status、data、facts、evidence、interaction、warnings、error。data 必须符合对应能力的结构；无结果时为 null，集合字段使用空数组。

| status | 含义 | 后续处理 |
| --- | --- | --- |
| succeeded | 调用成功，data 可解释 | 合并结果；不自动判定问题解决 |
| awaiting_input | 缺少用户选择或补充 | 由协调器转平台交互；不输出伪完成结果 |
| not_found | 已校验范围内未取得该业务对象 | 解释或重新选择；不暴露范围外对象存在性 |
| insufficient_evidence | 有效资料或必要规则输入不足 | 明确缺口，不生成业务结论 |
| unavailable | 依赖或必要配置不可用 | 返回可保留的其他步骤结果，提示未完成目标 |
| failed | 输入、执行或结果结构错误 | 保存错误；按 retryable 与有界策略处理 |

```json
{
  "schema_version": "service-capability.v1",
  "capability_id": "business.logistics.get",
  "step_id": "read-logistics",
  "status": "succeeded",
  "data": {
    "order_ref": {"source_system": "ecs", "source_id": "order-example"},
    "records": []
  },
  "facts": [],
  "evidence": [],
  "interaction": null,
  "warnings": [
    {"code": "NO_LOGISTICS_RECORD", "message": "当前未查询到物流记录。"}
  ],
  "error": null
}
```

成功查询得到空物流集合，不等于未发货或已签收；也不等于依赖不可用。资格 undetermined 使用 insufficient_evidence，data 中仍保留已知规则输入。

### 4.1 facts

每条事实包含 fact_id、kind、value、source_ref、observed_at。source_ref 包含来源系统、实体类型与原始 ID；observed_at 是实际查询时间。

value 按能力的数据结构约束。订单地址、收货电话等信息不属于联网排查场景的必要输入，默认不进入模型上下文或公开事实列表。

### 4.2 evidence

每条知识证据包含 evidence_id、document_id、revision_id、chunk_id、title、section、excerpt、page_start、page_end。页码未知时为 null；不填虚构页码。索引分数只用于排序诊断，不对用户表述为事实正确概率。

资料结果只包含已确认范围中的可访问发布版本。证据必须与给出的具体建议对应；不把所有召回片段都标成答案引用。向量命中后，再校验版本发布状态，防止撤回期间仍被使用。

### 4.3 interaction

内部能力可提出 kind、question、options、required_fields。kind 首版为 select_order、select_order_line、select_product、collect_detail。

协调器生成最终 interaction_id/version 并持久化。options 必须来自已授权查询结果，每项有 opaque option_id、展示文案；原始实体引用保留在服务端，不允许客户端修改选项后成为权威事实。

普通用户输入是待验证数据。模型可以建议补充项，不能自行填入用户未提供的序列号、故障结果或订单归属。

### 4.4 warnings 与 error

- warning：code、message；不放堆栈、数据库地址或认证信息。
- error：code、message、retryable；不展示内部请求体。
- 异常由适配器转换为上述结果；权限校验失败在查询之前拒绝，不降级成全库检索。
- 无任何可交付结果且发生技术失败时，由协调器抛出 PlatformError，使 Run=failed。
- 已有部分可信结果时可返回正常 Run 结果，加 warnings 与未完成目标，Case=needs_review。

## 5. 首版能力目录（新增内部 port）

| 能力名 | 必需范围 / 参数 | data 与限制 |
| --- | --- | --- |
| business.orders.list | 已授权 customer_ref | 订单候选列表及是否截断；不把截断列表计为全部订单 |
| business.order.get | customer_ref、order_ref | 订单与明细；保留 order_detail_id、sku_id、名称、数量和金额字符串 |
| business.logistics.get | customer_ref、order_ref | 实际物流记录；可为空 |
| product.resolve | 已验证 order_line_ref 或受控产品选项 | product_id、映射来源与确认状态；无映射返回 insufficient_evidence |
| knowledge.retrieve | 经过访问与适用性检查的 revision 列表、query | 证据列表；不生成面向用户的最终答案 |
| business.postsale.evaluate | 已校验订单与明确规则输入 | eligibility、reasons、missing_inputs、rule_version、evaluated_at；不提交售后 |

业务对象查找使用已有 CustomerRepository 参数化只读查询；新字段通过扩展投影返回。不能通过解析 GetOrderDetailAction 的中文 text 来恢复对象。

资格 eligibility 仅为 eligible、ineligible、undetermined。适用规则、所需时间锚点及配置在规则登记中显式说明；不新增或推断保修年限。

analytics.query 保持既有外部能力。后续服务分析使用批准的视图、指标和访问范围；其 SQL 结果不能成为业务权限或资格判断的绕行路径。

## 6. Worker 与前端结果

### 6.1 兼容原则

顶层 blocks 保留现有 text、table、sql、citation、artifact、options 结构。首版可用表格表达订单和规则结果，不要求先新增一套卡片协议。

新增 service_case 摘要，包含 case_id、version、status、customer_ref、order_ref、order_line_ref、product_id；与本轮无关的引用可空。只返回当前用户有权查看的引用。

新增 outcomes 数组，列出本轮各目标的 succeeded、not_found、insufficient_evidence、unavailable 或 failed 结果和相关 evidence_id。这样前端能区分已完成与未完成目标，不只依赖自然语言文案。

执行完成示例（合成数据）：

```json
{
  "blocks": [
    {"type": "text", "text": "已查询订单；当前没有物流记录，设备排查依据仍待补充。"}
  ],
  "service_case": {
    "case_id": "case-example",
    "version": 4,
    "status": "needs_review",
    "customer_ref": {"source_system": "ecs", "source_id": "customer-example"},
    "order_ref": {"source_system": "ecs", "source_id": "order-example"},
    "order_line_ref": null,
    "product_id": null
  },
  "outcomes": [
    {"goal": "logistics", "status": "succeeded", "evidence_ids": []},
    {"goal": "troubleshooting", "status": "insufficient_evidence", "evidence_ids": []}
  ],
  "warnings": [
    {"code": "PRODUCT_SCOPE_REQUIRED", "message": "尚未确认具体商品对应的资料。"}
  ]
}
```

合成示例用于展示部分结果；正常场景的目标还包括售后资格，outcomes 必须覆盖实际识别并接受的全部目标。

### 6.2 等待输入

Worker 顶层仍使用：status=awaiting_input、interaction、pending_action、blocks。新增 service_case 摘要；其持久化更新与 await_input 同事务，不仅把摘要暂存在返回值中。

interaction 继续包含 interaction_id、interaction_version、question、options。协调器补充 Case 关联与 kind；旧 flow/checkpoint、真实 option→entity 映射保留服务端。

现有协议可能把 pending_action 内部内容传给前端。统一链路需新增公开投影，去掉 checkpoint、thread、原始槽位与内部参数；旧客服前端兼容字段单独保留，不直接扩大共享返回对象。

citation 为前端兼容继续保留 documentId，新增 revisionId 及可空页码字段。它们是计划中的类型扩展；不能假设当前前端已完整声明或展示版本。内部 Evidence→citation 由适配器转换，不重复命名同一公共字段。

## 7. REST 兼容与新增设计

已有 `/api/v1` 路径继续使用，以下扩展尚未实现。

| 路径 | 设计变化 |
| --- | --- |
| POST /sessions | 保持现有结构，返回 session_id/version |
| POST /service-cases | 新增：session_id、idempotency_key；创建 open Case 并绑定会话，返回 case_id/version；业务范围后续经受控选择确定 |
| GET /service-cases/{case_id} | 新增：返回 Case 快照、最新有效交互与相关 Run 引用；检查 owner |
| POST /sessions/{id}/runs | auto 统一场景新增 case_id、expected_case_version；既有专业请求不强制携带 |
| POST /sessions/{id}/inputs | 统一场景新增 case_id、expected_case_version；沿用现有 text 字段，选项提交 opaque option_id；按挂起能力恢复 auto |
| POST /sessions/{id}/actions | 旧客服路径保持原 action_id/service_version；首版统一交互不走该路径 |
| POST /service-cases/{case_id}/confirm-resolution | 新增：expected_case_version、answer_run_id、idempotency_key；仅 answered 可确认，校验目标 Run 属于当前 Case 且对应最新待确认答复 |
| POST /service-cases/{case_id}/close | 新增：expected_case_version、reason、idempotency_key；首版 reason 为 archived_resolved 或 user_ended，分别要求 resolved 或显式结束跟进 |
| GET /runs/{id}、GET /runs/{id}/events | 保持既有快照与 SSE 包格式；结果中增加 Case 摘要 |

两步创建 Session 与 Case 不会调用模型或业务库；Case 创建失败可以按幂等键重试。未绑定 Case 的 Session 可继续作为旧专业入口使用。首版两侧一对一，已绑定 Session 的新 auto Run 不得关联另一 Case，也不将既有 Case 挂到新 Session。下一件问题使用新的 Session 与 Case。

没有设计普通用户自行选择任意 customer_id 的公共接口；客户授权初始化使用受控配置/管理流程，缺少授权时明确阻断业务查询。

### 7.1 SSE 映射

| 既有事件 | 统一场景处理 |
| --- | --- |
| run.queued / run.started | 更新执行指示，不等于 Case 已答复 |
| run.waiting_input | 统一交互的规范事件；包含公开 interaction 与 service_case |
| input.required | 旧专业能力事件继续兼容，统一场景不同时重复发两种 |
| input.consumed | 停止等待旧 Run，根据 continuation_run_id 订阅新 Run |
| run.completed | payload.result 为公开结果；读取 service_case.status，不能固定显示“问题已解决” |
| run.failed / run.cancelled | 先读 Run 结果，再刷新 Case 快照确定业务状态 |

auto 的 run.waiting_input 需显式修改当前按 mode==service 选事件名的逻辑。客户端断线带 Last-Event-ID 续订；sequence 按 run_id 独立，切换 Run 后不复用旧游标。

SSE 是事件流，快照是当前状态。未收到结束事件时读取 Run 与 Case 快照；断线本身不取消后台任务、不确认解决、不自动重提请求。Case 快照和 interaction 提供同一版本的原子读取，避免页面拼接不同时间的状态。

## 8. 并发、恢复与成本边界

- 每次提交锁定 Case 和 Session，并按固定顺序取锁；检查 Case/Session 关联、版本、活动 Run 与幂等请求摘要。
- 同一 Case 的执行串行；独立的只读子步骤可并发，各自使用独立 AsyncSession。
- 平台已有 worker_concurrency、模型超时和租约机制继续使用；新协调器继承同一预算，不能子步骤各自创建无限队列。
- 步骤结果以 case_id、计划修订、step_id、输入摘要及结果引用持久化；只有范围、发布版本和事实时效仍有效才复用。
- 重试次数与超时使用实际配置，首次失败先分类；权限、输入、过期交互和无证据不自动重试。可恢复依赖故障采用有界退避。
- 一次组合服务原则上只在最终答复阶段生成用户答案；简单结构化结果可直接渲染，必要的意图识别单独计入调用预算。
- 模型最终生成失败仍保留已验证的结构化事实块及明确警告；若没有可交付内容则 Run=failed。不能把通用模型知识伪装为文档检索结果。
- 发布前验收需单独授权；本文不运行模型调用、SQL、索引写入或测试。
