# 掌柜智元 · AI 客服、Harness 与工作台溯源设计评审

> 评审基线为 `alerts-cli` 仓库 `master / b4ea95a`。本文补充 [工作台原设计](WORKSPACE_DESIGN.md) 与 [项目计划](PROJECT_COMPLETION_PLAN.md) 中的 C1、C3、C4 及资料核验工作。结论来自源码静态核对。文中状态指现有契约，界面和实施顺序属于提案。未接入运行环境，未做安全漏洞挖掘、测试或浏览器验收。

**第一阶段先解决同一问题给出不同结论、答复发出后被推翻、原文定位到错误对象三类问题。** 继续使用现有 Vue、FastAPI、LangGraph、Worker、MySQL 和 SSE。先统一确定性规则、结果发布和引用标识，再考虑新模型或新增执行节点。

[交互稿 · 聊天与原件核对](workspace-evidence-preview.html)使用合成手册与示意图，不读取业务记录。先点正文 [1]、[2] 切换原页，再切换“资料状态”查看无法精确定位时的处理。切到“待选商品”可对比有、无适用手册的两条路径。图中页码、设备和答复仅用于说明界面。

## 1. 从用户问题追到实际执行入口

用户问“显示器没有画面，先查哪里？也帮我核对一下售后资格。”客服需要分别确认用户指的是哪件商品、资料是否适用于该商品、订单状态是否足以判断售后窗口。即使第三件事暂时没有结论，前两件事的有效依据也应保留。若第一件事未确认，后续结论必须标出适用边界。

```mermaid
flowchart TB
    Q[工作台提问] --> M{模式与上下文}
    M -->|普通 auto| A[AutoRouter 分段或澄清]
    M -->|已有服务问题或目录型号提示| U[UnifiedServiceExecutor]
    M -->|独立客服| S[CustomerFlowExecutor]
    M -->|知识问答| K[KnowledgeExecutor]
    A --> S
    A --> K
    A --> D[经营问数]
    S -->|单目标| F[Flow 与 checkpoint]
    S -->|多目标| U2[execute_direct]
    U --> B[确认客户、订单、明细及适用资料]
    U2 --> B
    B --> G[按目标读取业务事实或手册]
    C[商品助手 catalog_context] --> H[CatalogExecutor]
    F --> R[拟统一的业务结果与证据核对]
    G --> R
    K --> R
    H --> R
    D --> R
    R --> T{最终结果}
    T -->|缺少用户选择| I[await_input 与唯一有效交互]
    T -->|可以交付| P[complete_run 写入结果和终态事件]
    I --> V[工作台和历史恢复]
    P --> V
    V --> E[当前答复的原文、页图或图示]
```

图中各分支由 Worker 调用 `execute_capability` 包裹。拟统一的核对步骤在各入口最终交付前执行，保留各能力自己的规则。图中省略了取消、失败和租约回收，相关优先级见第 3 节。

| 核对点 | 已有能力及边界 |
|---|---|
| [工作台分流](frontend/src/platform.ts#L397) · [能力注册](backend/src/zhanggui/capabilities/bootstrap.py#L31) · [AutoExecutor](backend/src/zhanggui/catalog/capability.py#L299) | 普通 auto、带 `case_id` 的服务问题、带 `catalog_context` 的商品助手走不同入口。只改一个提示词或只改 `AutoRouter` 无法覆盖全部路径。 |
| [客服入口](backend/src/zhanggui/service/flow_executor.py#L119) · [服务问题](backend/src/zhanggui/unified/capability.py#L108) | 单目标可走 Flow，多目标转 `execute_direct`。后者复用订单解析和目标读取，返回前移除 `case_status`。只读查询、交互版本、客户与资料复核、演示标记应保留。 |
| [执行器](backend/src/zhanggui/orchestration/harness.py#L276) · [Worker](backend/src/zhanggui/workers/runner.py#L190) · [仓储](backend/src/zhanggui/storage/repository.py#L1094) | 已有调用计数、超时、进度、租约、取消、结果落库和部分一致性校验。`harness.py` 管执行过程，业务结论分散在能力层、路由、摘要和仓储。 |
| [工作台恢复](frontend/src/services/run-events.ts#L118) · [答复显示](frontend/src/views/ChatView.vue#L430) | 已有代次与序号处理、取消冻结、交接旧交互清理、摘要、正文、图集与来源。改造要复用同一份结果，让直播、重连、历史进入同一渲染路径。 |

## 2. 按影响排序的缺口

P0 表示会影响业务判断、结果交付或证据指向。P1 表示会误导理解、阻断续办或降低可诊断性。以下均给出代码依据和触发条件，未推断线上发生次数。

### P0-1 · 同一订单的售后判断可能随问法变化

[只读 Flow](backend/resources/service/flows/flow_postsale_check.yml#L3) 调用 [CheckPostsaleEligibleAction](backend/src/zhanggui/service/actions.py#L195)。状态未知时与未签收共用文案。签收时间缺失时用创建时间代算，时间全缺时会落到“符合售后申请条件”，未来时间也可能落入该分支。多目标路径使用 [evaluate_eligibility](backend/src/zhanggui/unified/contracts.py#L143) 和 [业务时区](backend/src/zhanggui/unified/capability.py#L461)，缺失或未来签收时间返回 `undetermined`。[交易侧](backend/src/zhanggui/commerce/fulfillment.py#L20) 还判断行级在途售后及剩余数量。

**决策**　Flow 与多目标复用既有判断函数和同一业务时钟，保留现有整天计算、配置窗口与边界。不用创建时间推算签收，不在前端重算日期。客服显示“订单满足当前签收及期限规则，尚未提交售后”，没有行级依据时不承诺可退数量或申请会成功。状态缺失和签收时间缺失分别说明，避免建议用户重复提供系统应有的数据。

### P0-2 · 型号手册独立答复与服务问题落库规则冲突

[无订单技术咨询](backend/src/zhanggui/unified/capability.py#L233) 在缺少客户范围等条件下允许按已知型号独立查资料，[返回处](backend/src/zhanggui/unified/capability.py#L304) 固定写 `needs_review`。当请求只有技术目标、该目标成功且没有摘录降级时，[complete_run](backend/src/zhanggui/storage/repository.py#L1114) 要求 `answered`，否则抛出 `INVALID_CAPABILITY_RESULT`。这是有条件的契约冲突，混有未完成业务目标时不属于该情形。

**决策**　把当前仓储判定提取为业务层与仓储共用的纯函数。只统计用户本次确实请求的目标。未请求查单时不制造查单失败。若产品要求“仅凭目录型号一律待核对”，需一并明确该业务原因、摘要、落库和确认解决条件，不能单改返回字符串或删除仓储校验。

### P0-3 · 新订单号可能输给已绑定的旧订单

[resolve_order](backend/src/zhanggui/unified/capability.py#L138) 先取已有客户、订单和商品行，只在没有旧订单时读取本轮明确单号。补充 `field == "query"` 时只更新问题与目标。[统一服务](backend/src/zhanggui/unified/contracts.py#L138) 识别带“订单号”的写法，[独立客服](backend/src/zhanggui/service/intents.py#L20) 可提取其他形式，且 [初始化槽位](backend/src/zhanggui/service/flow_executor.py#L227) 读取整句。若旧问题已绑定订单，用户明确改问另一笔，可能仍在旧范围内作答。

**决策**　先从纠正、否定处理后的有效子句识别候选，再与现有绑定比较。相同则继续，不同则暂停涉及订单的目标，明确显示“本次提到另一笔订单，请确认查询对象”。优先沿用现有新会话路径。未经明确选择不得覆写旧问题、借用旧明细或沿用旧型号。多单号未明确分配目标时先澄清。订单选项 [目前最多 10 笔](backend/src/zhanggui/unified/capability.py#L198)，旧单需要给出可行的新查询入口，不把任意文本塞进选项型交互。

### P0-4 · 核验晚于正文完成，冲突回退又丢失引用

[知识问答](backend/src/zhanggui/knowledge/capability.py#L380) 在开启渐进交付且证据有完整版本时，先发布 `content.completed` 和成功进度，再运行 NLI。高置信矛盾触发后，[回退代码](backend/src/zhanggui/knowledge/capability.py#L411) 以单个文本块替换结果，留下编号但没有配套的 `citations` 和 `citation` 块。[前端终态](frontend/src/services/run-events.ts#L184) 优先用最终结果替换现有块，可能先后显示两版内容。渐进交付[代码默认关闭](backend/src/zhanggui/core/config.py#L226)，线上开关未知。回退丢引用与渐进开关无关。

**决策**　先核对适用范围、冲突、引用和最终文本，再按同一组证据生成正文、引用、图示及摘要。正常和摘录分支共用 [to_blocks](backend/src/zhanggui/knowledge/capability.py#L163) 的绑定逻辑，保留修订与原片段 ID。摘录仅选与本题相关、已允许展示的片段。原文自带的方括号编号不能被重新解释为系统引用。无法绑定则明确“仅有相关资料，未能定位该结论”。已知会被替换的正文只发核验进度。

### P0-5 · 自动路由把引用改成了两个身份

[合并分支](backend/src/zhanggui/orchestration/auto_router.py#L315) 为块 ID 和正文块的 `citations[].id` 加入目标前缀，来源对象只改 `sourceNumber`，保留原 `citation.id`。[前端解析器](frontend/src/services/citations.ts#L34) 用片段、文档、修订和页段进行完整匹配。普通 auto 即使只有一个有来源的知识目标，也可能出现底部有来源、正文编号却无法点击。

**决策**　命名空间只用于展示块，原片段 ID 始终不变。合并时同步重排展示序号、引用描述与正文标记，引用键全字段一致。历史兼容仅在能唯一还原原键时生效，保留原始记录。禁止遇到重号就取第一条。后端 [识别三种括号](backend/src/zhanggui/knowledge/sufficiency.py#L54)，前端 [会跳过相邻方括号并只解析半角数字](frontend/src/services/citations.ts#L88)。只对已绑定标记做规范化，保留代码、链接和普通数字。

### P0-6 · 同页图示不一定是整页，整页框不能直接套用

原 PDF 不可用时，[图示查找](backend/src/zhanggui/knowledge/visual_evidence.py#L569) 选同页首个资产，将最高图示页码作为页数。[入库](backend/src/zhanggui/knowledge/ingestion/upload_worker.py#L70) 允许一页多图。[回退预览](backend/src/zhanggui/knowledge/visual_evidence.py#L663) 读取同文档、修订、物理页的最多 8 个规格框，没有按本次引用逐条匹配。读取端返回的是 [图示资产](backend/src/zhanggui/knowledge/visual_evidence.py#L860)。若它是局部图，位置及比例可能完全不同。实际库存中整页和局部图的比例未知。

**决策**　仅在画布身份相同或存在可验证的裁切变换时叠框。`minio_figure` 默认标“第 N 页图示”，无法确认整页时隐藏整页框和总页数。单页多图缺少唯一关联时显示可核对的候选或退为摘录。图示页码最大值不能承担文档总页数语义。

### P1 · 影响可用性与扩展的其他问题

| 位置 | 静态证据和影响 | 建议 |
|---|---|---|
| [评估](backend/src/zhanggui/knowledge/sufficiency.py#L420) → [自动汇总](backend/src/zhanggui/orchestration/auto_router.py#L263) | 单项 `evidence_status` 的不足列表漏掉 `conflict` 与 `partial_with_gap`。冲突分支会返回一个有文字的空依据答复，若其他条件未命中，可能被算作成功。 | 将评估结果映射为明确结论。冲突单独说明，部分覆盖只列可确认事实和缺口。 |
| [知识入口](backend/src/zhanggui/knowledge/capability.py#L355) · [客服](backend/src/zhanggui/unified/capability.py#L512) · [商品](backend/src/zhanggui/catalog/capability.py#L167) | 独立知识路径对明确范围的冲突停止确定性回答，客服提前返回集合仅含 `insufficient/withheld`，其余依赖后续提示及校验。商品和客服直调答复方法，未经过独立知识入口的后置 NLI。 | 共享事实级核对策略，保留场景差异。对无有效引用而用全部候选核对的 [NLI](backend/src/zhanggui/knowledge/nli_verifier.py#L234)，不得标成“已逐句核实”。 |
| [子目标](backend/src/zhanggui/unified/capability.py#L323) · [自动路由](backend/src/zhanggui/orchestration/auto_router.py#L215) | 子执行器一返回就发“完成线路”，即使正在等用户输入。合并将原始英文状态写进正文。子项警告存在于 `_item`，`_combine` 未统一汇入顶层。 | 进度表示执行阶段，目标结论单列。保留已知警告，按目标归属去重，等待、失败与部分成功分别显示。 |
| [来源统计](backend/src/zhanggui/orchestration/decision.py#L71) · [客服证据](backend/src/zhanggui/unified/capability.py#L503) | 摘要按文档修订和页段去重，技术目标证据列表可包含全部检索片段。未出现引用标记时 `to_blocks` 也可能列候选。 | 区分“实际引用”“相关材料”“涉及页段”，只对真正绑定的证据显示可追溯。 |
| [会话来源](frontend/src/WorkspaceApp.vue#L156) · [反向定位](frontend/src/views/ChatView.vue#L251) | 会话按内容键去重，查询文本从最新匹配轮次回找，DOM 取首个命中。侧栏列表基于原块，未像 [正文](frontend/src/views/ChatView.vue#L60) 一样补入后端任务 ID。 | 会话可按资料分组，定位保留每次出现。缺少任务时只显示可读摘录，不借其他轮次补齐。 |
| [图示读取](frontend/src/services/figures.ts#L20) · [查看原页](frontend/src/components/blocks/FigureGalleryBlock.vue#L101) | 图示解码没有保留来源对象，跳转只带修订、页与任务。[文档页](frontend/src/views/KnowledgeView.vue#L63) 要求唯一引用。同页多引可能无法落到原句。 | 有唯一映射才附原引用 ID，无唯一映射保留图示上下文并让用户选，不取消唯一性检查。 |
| [工作台预览](frontend/src/components/workspace/VisualEvidenceViewer.vue#L136) · [来源卡](frontend/src/components/blocks/RerankedSourceDeck.vue#L45) | 远端框未像本地框一样按页过滤。隐藏框会改变“原件框选”标签。相关度被限制到 0–1 转百分比。[hasBbox](backend/src/zhanggui/knowledge/capability.py#L252) 是文档关联锚点统计。 | 可信度与显隐独立。查看前只承诺“查看原文”，查看后按真实命中分级。检索分只供深度排查。 |
| [调用计数](backend/src/zhanggui/orchestration/harness.py#L164) · [超时](backend/src/zhanggui/orchestration/harness.py#L295) · [缓冲写入](backend/src/zhanggui/workers/runner.py#L190) | 上次已报告用量决定下次能否启动，单次长输出、并行、未报告及新 attempt 不等于全程硬上限。执行超时未包住后续 flush 与落库。 | 预算范围、缺报和结算时间分开记录。为收尾保留时间，具体策略见第 3 节。 |
| [客服措辞](backend/src/zhanggui/service/routing.py#L50) · [普通 auto 入口](backend/src/zhanggui/orchestration/auto_router.py#L165) | “还能申请售后吗”包含动作短语，当前规则可能在资格识别前直接拒绝，尽管用户只想了解能否申请。 | 保留写操作拒绝。对意图不明确的问题给出“仅核对资格，不提交申请”的澄清方式，用户确认后只进入已有查询流程。 |
| [发问](backend/src/zhanggui/api/schemas.py#L29) · [预览入参](backend/src/zhanggui/knowledge/visual_evidence.py#L36) · [前端请求](frontend/src/components/workspace/VisualEvidenceViewer.vue#L67) | 任务问题上限 32,000 字符，预览的可选 `query` 上限 500。工作台把整条原问题传入，同一条合法长问题可以在预览时触发参数校验失败。 | 优先传本次命中的短子句。没有可靠子句且超长时省略可选查询，保留原片段 ID、修订和摘录。标题按 256、摘录按 2,000 的现有上限处理，绝不截断标识符。 |

## 3. Harness 的职责与交付顺序

### 3.1 不同层级各回答一个问题

| 层级 | 现有依据 | 工作台应表达的事实 |
|---|---|---|
| 任务是否还在执行 | `Run.status`、`attempt`、事件序号、冻结和拒读标志 | 排队、运行、取消中、已取消、中断、失败、待补充或完成。`completed` 仅表明任务已经返回。 |
| 每个目标有无结果 | `outcomes`、`capability_results`、`routing.status` | 区分查到记录、未查到记录、依据不足和服务不可用。内部能力结果只在服务端归纳，界面读取已有公开结果。 |
| 每条依据能否支撑结论 | `evidence_assessment(s)`、`coverage_matrix`、`missing_facts`、`conflicts`、`answer_kind`、`warnings` | 哪些事实可回答，哪些存在冲突或缺失，当前给的是摘录还是结论。没有评估记录时不显示“已核验”。 |
| 服务问题是否结束 | `ServiceCase.status` 与命令回执 | 仅绑定服务问题时显示。`answered` 为已答复，`resolved` 才是确认解决。关闭、放弃补充和确认解决各有不同语义。 |

**合并优先级**　拒读或资料失效时先撤下相应内容。已取消、失败、中断沿用服务端终态。等待用户输入时保留能独立交付的分支，只激活一个版本匹配的交互。其余情况下，按目标分别标注事实、缺项、冲突或回退。运行结束不清除未解决的业务提示。只有当前服务问题允许确认时才显示 [已有的解决确认操作](frontend/src/components/ServiceCaseCard.vue#L76)。

| 目标证据 | 对用户的答复方式 | 对执行流的约束 |
|---|---|---|
| 明确且有支持 | 结论后就近跟原文编号。业务事实标明来源类别与实际查询时间。 | 先确定引用映射，再生成最终块。 |
| `partially_supported` 或 `partial_with_gap` | 分开列可确认项与资料未覆盖项。没有受支持项时不拼装对比结论。 | 在现有目标状态内保守映射，保留原评估细节，避免笼统的“全部完成”。 |
| `conflict` | 列冲突点和各自出处。没有可公开的绑定出处时只说明冲突，暂停判断。 | 不通过重复生成选出貌似可信的一方。判断型号、版次或适用条件是否不同。 |
| `ambiguous` 或目标对象不唯一 | 仅问能改变下一步的一个问题，如“请先选择使用中的商品”。 | 真实选项走 `awaiting_input`。没有可执行交互时显示缺项，不生成假按钮。 |
| `insufficient`、`withheld`、无可用资料或外部能力不可用 | 区分“没有依据”和“本次未能读取”，保留其他目标已确认的事实。 | 确定性缺项不重复调用模型。业务失败不得伪装为资料不足。 |
| `extractive_fallback` | “以下为资料摘录，未形成完整判断。”说明截断，逐条可寻源。 | 仅交付已核准的原文片段，不沿用被替换答案的引用、图示或解决状态。 |

### 3.2 一次答复只发布一份可以回放的结论

1. **入口判定。** 复用当前只读约束、[确定性分段与澄清](backend/src/zhanggui/orchestration/auto_router.py#L182)。把“需要补订单”和“先查适用手册”作为不同依赖。用户只问技术问题且型号范围已明确时，不强迫先选订单。涉及已购商品的适用性仍需原有订单行依据。
2. **选择对象。** 已绑定的客户、订单、行项目与本轮明确对象不一致时，受影响的目标先暂停。切换客户使订单、明细和对应资料失效，切换订单使旧明细和业务快照失效，切换型号或修订使原技术证据失效。旧轮历史保持原关联。用户补充只消费当前交互，不把后续新问题当作上一轮的槽位值。
3. **按依赖执行。** 继续沿用统一服务的 `TaskGroup`。只并行无共享写入、已完成范围确认的读取。独立分支故障允许保留其他分支。取消、失去租约、任务超时与发布前复核失败由外层处理，不能转译为业务“未查到”。[现有自动路由](backend/src/zhanggui/orchestration/auto_router.py#L220) 最多串行调度三个目标，先解决共享预算和块标识，再评估是否并行。
4. **核对并收敛。** 记录本次业务观察时间，保留适用型号、修订和证据对应关系。现有 [发布前重读](backend/src/zhanggui/unified/capability.py#L357) 会核对订单和关联，但输出仍基于先前的 `detail`。如果签收状态、签收时间等关键事实发生变化，优先只重算受影响目标。若无法取得一致结果，标明“记录已变化，请重新查询”。不把旧快照呈现为最新状态。
5. **确定最终内容。** 同步生成引用列表、正文标记、对应图示、摘要、目标状态及业务问题状态。没有显式逐句绑定时把材料放在“相关资料”。原文中自带编号的摘录由程序绑定，不依赖在拼接后的全文里猜测。确定性售后规则不交给 LLM 再改写。
6. **发布与恢复。** 可先发排队、查单、核对手册等真实进度。受核验约束的正文定稿后再完成块。图示仍在加载时，仅使用已确认属于该答复的占位。取消、重试与失效继续走现有 `blocks.reset`、`block.invalidated` 和终态事件。以可读的最终快照为准，重连不能拼回旧版本。沿用 [输入交接处理](frontend/src/services/run-events.ts#L178)，历史选项不可再次执行。

### 3.3 执行预算、观测与降级

- **先分清范围。** [代码默认值](backend/src/zhanggui/core/config.py#L38) 为 12 次模型调用、32,000 个已报告 Token、执行 180 秒，实际配置未知。当前 `ExecutionState` 每次执行新建。分别记录单次执行、同一任务各次尝试和同一问题多轮的消耗。先保留现行限制语义，跨轮硬限制需业务确认。
- **预算不足时先保业务结果。** 新增调用前估算输入和最大输出，在同一执行上下文内为并发调用预留额度，结束后按已报告用量结算。缺报显示“用量不完整”，不得按零结算。预算不足优先放弃可选改写、额外图示与重复生成。证据核验不能因预算不足而自动通过。无法继续时保留已经核准的可交付部分。
- **时间分段。** 分别记录排队、检索、首次可读正文、核验、提交和界面可用时间。外层收尾预留由实际分位数决定。对 [EventBuffer](backend/src/zhanggui/orchestration/delivery.py#L88) 记录等待、合批与延后交付，不再把执行器返回当作用户已看见。大块已有延后到最终快照的机制。
- **进度要闭合。** [publish_progress](backend/src/zhanggui/orchestration/harness.py#L256) 计算时长后只写日志，[普通写入路径](backend/src/zhanggui/storage/repository.py#L1059) 仅透传标题和状态，[前端](frontend/src/services/run-events.ts#L224) 已能读取时长。两种传输路径可同步已有可选时长语义。开始与结束沿用同一中文标题，内部 `step_id` 不作为展示文字。并行步骤时长不能相加当作用户等待时间。
- **解释有限度。** [决策摘要](backend/src/zhanggui/orchestration/decision.py#L117) 只显示路由、执行目标、范围、依据、缺项和可公开异常原因。NLI 引擎可能为本地词法或远端服务，须明确来源和“未执行”状态。记录失败类型与计数即可，不记录整段对话、原件内容、访问地址或内部推理。
- **兼容已有协议。** [v1 解码器](frontend/src/services/decision-summary.ts#L88) 约束状态、目标数量和来源数量。普通 auto 的能力目标与客服子目标不能直接拼成超长数组。先按现有能力层次汇总，明细放到已有正文和评估块。新层级需要单独评审版本与老客户端回退。

## 4. 聊天与工作台布局

### 4.1 标准视图以当前答案为中心

```text
会话列表       聊天 · 当前提问                         溯源 · 当前答复
               用户原问题                              [1] 资料名 · 修订 · 物理页
               答复概览  可确认的部分 / 尚缺的部分      原文摘录与适用范围
               设备排查  可确认的事实 [1] [2]           原件页图 + 当前命中
               售后初筛  尚缺签收时间，未提交申请         定位方式 / 命中切换 / 回到原句
               一行来源入口 · 展开详情                  当前答复其他引用
               当前有效的补充选择                        本会话其他引用（默认收起）
               输入区与草稿                            文档登记信息与现有原件入口
```

- **第一屏。** 先展示能做出决定的内容。单目标短答直接给结论。多目标回答以用户问题顺序分段，保留确定性模板和演示数据提示。资料未核实、未提交售后、沿用上轮查询等限制紧跟对应目标。正在生成时显示当前真实步骤，用户向上阅读后不强制跟随。
- **减少重复。** 当前 [ResultBlocks](frontend/src/components/ResultBlocks.vue#L115) 同时渲染来源条和精排卡，外层还有摘要和溯源侧栏。默认保留行内引用与一行来源汇总。首个引用即提供出处，全部来源、相关材料、排序信息按需展开。无正文绑定的业务结果不硬塞文献编号。
- **三种视图。** 复用 [标准、紧凑、深度](frontend/src/WorkspaceApp.vue#L906)。标准显示结论、依据和一个下一步。紧凑折叠过程与次要摘录，保留未确认条件、业务边界和有效选择。深度展开已有执行步骤、覆盖矩阵、冲突与回退原因。三者使用相同数据和定位状态。
- **续办。** [OptionsBlock](frontend/src/components/blocks/OptionsBlock.vue#L12) 继续核对交互 ID 和版本。候选卡的订单号、状态、商品摘要只用已返回内容。点击后等待受理，回执未知先读状态。待选择与自由输入区分，保留原草稿。旧题交接后仅显示“已补充，原选项已失效”。历史缺少后续任务关联时不猜跳转目标。
- **复制与反馈。** [当前复制实现](frontend/src/views/ChatView.vue#L181) 的正文编号可能脱离出处。建议增加“复制并附来源”，附公开标题、物理页、摘录标记和必要的限制，不附临时访问地址。已有反馈可区分“判断不对”“引用不支持”“原图框错位置”，仅在已有反馈契约能表达时上线细分。
- **布局与焦点。** 宽屏复用现有可调双侧栏，优先保证正文可读。左右栏挤压正文时先收会话栏，再将核验区改为覆盖式抽屉。手机用全宽核验视图，顶部固定“返回原句”，底部保留上一处、下一处。关闭时回到原触发按钮及滚动位置。加载异常使用文字说明，焦点、形状与文字共同传达选中态，尊重减少动态效果设置。

### 4.2 最容易误解的界面状态

| 当前情况 | 建议文案与交互 |
|---|---|
| 已找到适用手册，售后缺签收时间 | “排查步骤见手册。当前无法判断售后期限，订单缺少可核实的签收时间。未提交申请。”不要把资料引用接到售后句尾。 |
| 已查到物流，商品行尚未选定 | 保留物流查询时间。只有商品相关内容显示待补充。若仍在共同依赖阶段，显示等待选择，不提前声称物流已查到。 |
| 确认为演示映射 | 在具体型号附近常驻“演示映射，未核验实物型号”。不得折叠到深度视图里。 |
| 正文返回，当前分支仅有摘录 | 标明摘录与截断，允许核对已绑定来源。不能显示“已完整解决”。 |
| 上一轮留有独立结果 | 显示“沿用上轮查询”，时间缺失时不标“刚刚更新”。新查询另起任务，保留历史。 |
| 任务执行中断或取消 | 保留已有取消冻结与终态清理。只有收到服务端完成快照才显示“取消前已完成”。停止本次运行与结束服务问题应保持独立。 |
| 原件不可读取 | 资料仍可读但缺图时仅保留允许显示的摘录。访问范围失效时撤下旧图、旧摘录与待加载结果，等待服务端重新确认。 |

## 5. 从一句话回到原文、原页和原图

### 5.1 把原始证据和本次出现位置分开

以下是查找规则，全部基于已有信息组合。无需给数据库增加字段。

| 用途 | 使用什么 | 不能用什么代替 |
|---|---|---|
| 证据本身 | 现有 `citationKey`，包含 `id / documentId / revisionId / pageStart / pageEnd` | 当前排序、展示编号、标题或页码 |
| 某次出现 | 当前会话 + 对应 `backendRunId` + 消息 ID + 块 ID 或该消息内顺序 + 正文片段偏移 + 证据键 | 整个会话内该片段的首次或末次出现 |
| 画布 | 上述原文档和修订 + 返回物理页 + `page_source`。图示另核 `figureId` 和画布关联 | 同一页第一张图片或最近发布的修订 |
| 显示 | 本轮引用序号、选中命中序号、缩放与显隐，均属界面状态 | 不能用展示序号作为原文档 ID，也不保存临时页图地址 |

**正向。** 从 [TextBlock](frontend/src/components/blocks/TextBlock.vue#L33) 的实际片段读取引用与偏移，从消息对应的后端任务补齐 `originRunId`。侧栏、来源条与图示统一接收本次选择。以当前轮的用户问题为查询提示，补充轮次若只有选项值就不将其用作定位词。用 [现有预览接口](backend/src/zhanggui/api/routes/knowledge.py#L345) 和 [既有请求字段](backend/src/zhanggui/knowledge/visual_evidence.py#L36) 读取相同修订。响应必须属于仍选中的任务、引用、页面和请求。切换目标时中止旧请求，清空旧画布，图片加载完成后再应用选中框。

**反向。** 明确点“回到原句”时，先找对应消息，再找其中那次引用。一个证据被引用多次时提供出现位置选择。原文行内按钮当前没有与页尾来源条相同的 [DOM 定位标记](frontend/src/components/blocks/InlineCitation.vue#L94)，建议使用组件内引用注册和卸载清理。仅来源条可用时回到该条，原消息尚未载入时使用现有历史分页，定位不到则说明原因。不要静默跳到其他答复。用户只翻原件页时，不滚动聊天窗口。

**跨轮与刷新。** 右侧默认收集当前答复，另列本会话引用。相同资料可以折叠，但保留所属轮次与不同使用位置。旧记录缺修订、任务或唯一引用时明确降级。当前修订发生变化后只能重新读取原修订或提示不可用。用户自行打开新修订时，标明它与原答复分离。

### 5.2 定位质量与证据充分性分开显示

“框在什么位置”与“能否支持结论”是两个判断。精确框选也可能只是反例。资料冲突时仍可查看双方原文。

| 展示名称 | 必须具备的依据 | 视觉处理 |
|---|---|---|
| 原文定位 | 同一修订、同一物理页、同一画布，且片段锚点或逐字命中能唯一支持本句对应的原文位置 | 实线框、编号和同步原文。存在多行时按阅读顺序保留多个框。 |
| 相关位置 | 仅有片段前缀、关键词、模糊命中、翻译词、过宽的块或重复命中 | 虚线框并提示“相关位置，需核对上下文”。不默认移到另一页，不呈现定位概率。 |
| 仅定位到页 | 有可信整页但缺有效框、坐标异常、命中歧义无法消除 | 展示原页及摘录，不画整页兜底框。 |
| 原图示 | 有可读的局部图或独立图，不能证明与整页坐标等价 | 显示图注、所属页和可用的整页入口。若有对应整页，用户可对照。 |
| 仅有摘录 | 没有可用画布，且摘录仍允许显示 | 展示原文、页段和缺失原因。截断处明确标记，不显示放大、翻页。 |
| 无法访问 | 原件或关联任务当前不可读 | 立即停止展示失效内容，不将失效当作“无资料”。 |

- [原文预计算框](backend/src/zhanggui/knowledge/visual_evidence.py#L713) 命中同片段可优先，但仍要核实本次句子。规格定位可借鉴 [商品侧](backend/src/zhanggui/catalog/evidence.py#L340) 对 SKU、属性、修订、页和文档的联合约束。工作台缺少这些依据时不借用同页无关锚点。
- [动态检索](backend/src/zhanggui/knowledge/visual_evidence.py#L155) 的 `dynamic_exact` 也可能只是摘录前缀。`dynamic_spec_token`、`dynamic_fuzzy`、`dynamic_query_bilingual` 最多视为候选。[搜索返回值](backend/src/zhanggui/knowledge/visual_evidence.py#L315) 使用固定 0.9，不能解释为定位有 90% 可信度。现有数据不足以证明唯一时保持候选状态。
- [自动选页](backend/src/zhanggui/knowledge/visual_evidence.py#L379) 会跳过封面并允许扩大到前三页，[异页结果](backend/src/zhanggui/knowledge/visual_evidence.py#L810) 可替换初始框。建议保留“引用页段”和“当前浏览页”两者。优先锚定有效的原片段，范围外候选仅作为邻页浏览，默认不绑定结论。手动翻页继续用 `auto_locate=false`，保留“返回引用页”。
- 同页表格应同时保留行名、列名、数值及单位的上下文。双栏或跨页段落分开标示，避免合并成覆盖无关栏位的大框。扫描件只有 OCR 文本且没有可靠坐标时展示文本核对。工作台当前有摘录，不能把它声明为完整 OCR 层。

### 5.3 坐标与交互约束

1. 以**当前图片实际可见内容矩形**作为归一化坐标空间。原点在左上角。只接受有限数值和 `0 ≤ x1 < x2 ≤ 1`、`0 ≤ y1 < y2 ≤ 1` 的框，页码等于当前返回页。宽高或旋转、裁切依据不明时不宣称精确。不要用最小 1% 的矩形扩大真实证据，独立增大按钮点击区。
2. 对可见图片矩形 `(L,T,W,H)`，框为 `(L+x1W, T+y1H, (x2−x1)W, (y2−y1)H)`。图像与框放于同一内容层，同步缩放和拖移。排除 `object-fit` 留白、边框和工具栏。改变容器宽度、横竖屏或打开大图时重新计算。清晰度不足时提示原图分辨率限制。
3. 仅当有同一整页中的已知裁切范围 `(a,b,c,d)`，先取证据框与裁切范围交集，再将各点转为 `((x−a)/(c−a), (y−b)/(d−b))`。交集为空不画，部分截断显式提示，未知裁切关系不套公式。整页和裁图不可通过尺寸相似自动认定一致。
4. 打开时优先让命中和上下文同时可见。支持上一处、下一处、适宽、原位复位、隐藏标记和原文对读。焦点按命中顺序移动，有编号及文本替代。用户主动拖拽后，异步加载不抢回位置。隐藏标记只改视觉，不改定位等级和当前选择。
5. [工作台预览](frontend/src/components/workspace/VisualEvidenceViewer.vue#L308) 图片失败会退出大图，[图集](frontend/src/components/blocks/FigureGalleryBlock.vue#L55) 已有到期重取思路。建议仅在已知过期且当前任务仍可读时，按原条件重新申请一次预览，保留页和命中。一般加载失败给出手动重试，失效即清理。禁止把临时 URL 写入历史、反馈、复制文本或本地持久化。

### 5.4 组件分工

| 已有位置 | 建议调整 | 继续保留 |
|---|---|---|
| `WorkspaceApp.vue`、`ChatView.vue` | 在页面层维护选择和返回焦点。按消息、原始任务和片段位置建立索引。 | 原稿、会话恢复、跟随滚动、侧栏尺寸、主题 |
| `ResultBlocks.vue`、`TextBlock.vue`、`InlineCitation.vue` | 一份引用映射驱动正文、底部和侧栏。仅在主动展开时显示精排卡。 | SQL、表格、图表、商品卡、选项及旧块兼容 |
| `RunSteps.vue`、`DecisionSummary.vue` | 标准视图优先当前目标与限制，深度视图再看步骤、耗时和覆盖事实。 | 原服务端状态及可读范围，不通过中文文案反推状态 |
| `WorkbenchContextPanel.vue`、`VisualEvidenceViewer.vue` | 右侧始终注明本轮、修订、页和定位质量。原图、摘录及翻页保持同步。 | 现有请求取消、原件查看、放大、键盘关闭与焦点恢复 |
| `EvidencePreviewModal.vue`、`FigureGalleryBlock.vue` | 与工作台共享画布、坐标过滤、缩放和命中导航逻辑。商品、知识和图示分别适配。 | [商品文本核验与原版面](frontend/src/features/catalog/components/EvidencePreviewModal.vue#L84)、各自的数据接口与业务入口 |

## 6. 实施顺序与决策记录

| 批次 | 首批落点 | 完成条件 | 回退边界 |
|---|---|---|---|
| A · 客服判断 | `service/actions.py`、`unified/contracts.py`、`unified/capability.py`、`storage/repository.py` | 相同事实与时钟产生相同售后结论。服务问题状态与持久化判断一致。跨订单指代有明确处理。 | 保留只读边界与旧版本快照。无法判定时显示待核查。 |
| B · 发布顺序 | `knowledge/capability.py`、`orchestration/auto_router.py`、`orchestration/decision.py`、`orchestration/harness.py` | 正文只定稿一次，冲突不报成功。摘录仍有真实引用。路由合并后全部可点击标记都能唯一对应来源。 | 暂停受影响路径的提前正文发布，继续交付进度与核准终态。 |
| C · 原件定位 | `knowledge/visual_evidence.py`、`services/knowledge.ts`、`services/citations.ts`、`VisualEvidenceViewer.vue`、`WorkspaceApp.vue` | 同页不同图不混用坐标。错误页、错误修订和非唯一对象不标精确。原问题较长仍能核对引用。 | 不确定时退到页、图示或已允许摘录，保留原始关联。 |
| D · 工作台 | `ChatView.vue`、`ResultBlocks.vue`、`TextBlock.vue`、`InlineCitation.vue`、`WorkbenchContextPanel.vue`、`DecisionSummary.vue` | 标准、紧凑、深度共享相同事实。正向与反向定位回到同一轮。移动端可返回原句，旧交互不会重新生效。 | 先保留来源条与既有详情入口。按组件替换，避免全局样式覆盖。 |
| E · 扩展 | 图集、商品弹窗、进度展示和执行观测 | 证据画布复用，不改商品和知识读取边界。可区分等待时间、执行时间、使用量完整性和回退原因。 | 保留独立适配层和已有协议。新指标不完整时明确未知。 |

**实施依赖。** A 与 B 可按业务边界分别推进。C 的画布纠错可先行，跨轮定位要以 B 的稳定引用键为基础。D 在 B 和 C 的结果语义稳定后接入。E 中的计数和耗时宜与 A–D 同步补齐，组件复用可以单独推进。首个交付切片优先覆盖 P0-1、P0-2、P0-3，既能减少错误业务结论，又不需要更换模型或迁移历史记录。

### 待评审的架构决策

| 决策 | 选择与依据 | 代价及暂缓的替代方案 |
|---|---|---|
| ADR-01 业务判断 | 使用已有确定性函数和一次业务时钟。交易侧保留额外的明细约束。 | 需逐入口对齐历史文案。暂缓让模型自由判断资格。 |
| ADR-02 执行与交付 | 核验在定稿之前完成。进度可提前，事实按共同状态发布。 | 首段可读结论可能变晚。保留过程反馈，避免事后替换造成误读。 |
| ADR-03 证据身份 | 既有原文键保持不变，增加前端出现位置索引。 | 需处理旧记录歧义。暂缓迁移全部历史记录及重编号持久化。 |
| ADR-04 原图查看 | 共享坐标与查看交互，分开适配 PDF、图示与商品规格。 | 多一个显示适配步骤，换取不同画布的正确语义。暂缓合并业务接口。 |

### 下一阶段可量化的收益

先按直接客服、普通 auto、服务问题、知识、商品分别建立基线，区分新旧消息、是否回退及定位方式。以下是指标口径，不是现有实测数据。无分母或无可用记录时显示未知。

- **售后结论分歧率**　同一订单事实、同一评估时间、相同窗口规则下，各入口结果不一致的可比较组数 / 全部可比较组数。排除行级限制差异。
- **定稿后语义变更率**　完成块与终态在正文、结论或引用集合上有变化的任务 / 发出过完成块的可比较任务。剔除临时媒体地址与样式变化。
- **可追溯性**　分别记录已绑定引用的唯一解析率、可读原页加载率、精确框人工复核正确率。页图加载成功不能代替框选正确。定位只能到页的情况单独统计，避免通过隐藏难例抬高指标。
- **补充完成情况**　按原交互与后继任务关联统计已交接、已放弃、仍等待和结果未知。另看同一缺项重复询问次数，避免把关闭服务问题算成解决。
- **体验与成本**　比较首次有效结论、首次可读原件和任务提交耗时的中位数及 P95，同时看每次执行模型调用、用量缺报率、回退原因。指标只使用脱敏计数，不收集原始对话或原件。

**扩展方向**　先利用已有关联、范围和回退记录定位最常见缺项。再按反馈归因安排资料修订、锚点补齐和问法澄清。对于长期不能解决的问题，可设计用户确认后复制的人工接续摘要，仅含允许展示的已确认事实、尚缺项和可重查出处。现阶段不假设已有人工工单系统，不自动发送或提交办理。新增持久字段、接口、自动决策和写操作均需另行确认。

## 未完成与暂缓

本轮交付为静态评审、架构与界面设计。A–E 均为待实施事项，未改生产代码、配置、数据或服务。实际开关、历史命中比例、原图裁切分布、设备端布局和运行耗时均未测量。未生成、修改或运行测试，未进行浏览器验收。
