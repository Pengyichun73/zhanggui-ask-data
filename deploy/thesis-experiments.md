# 毕业设计评测方案与执行基线

题目：**基于大语言模型、RAG 与 MCP 的可信智能服务工作台设计与实现**

## 当前口径（2026-12-23）

- 论文主线为“通过证据约束和受控执行，提高商品与经营服务中大语言模型处理的可靠性”，分别讨论证据召回、回答依据和受控执行，不按功能数量评价创新。
- 毕设范围以 `release-gate-audit-20261220-v5.json` 为准：`acceptance_scope=thesis_ai_service`、`ready=true`、`production_enablement=false`。下文按日期保留的 `ready=false` 是历史商业门禁结论，不覆盖当前毕设口径，也不代表本次运行验证。
- 知识金标 16 题中 15 题纳入人工事实评价且通过，1 题排除。独立泛化的 14 道答案复核与 13 道正向检索分母分开报告；Dense 与 Hybrid 在独立集均为 13/13，不宣称混合检索普遍更优。
- 固定支持题的真实登录 8/8、模型调用为 0，属于确定性路径；`n2-analytics-readiness-phase3.json` 的单条样本有 4 次模型调用，属于模型路径。不得把两者合并为 LLM Text2SQL 准确率。
- 本轮将缺资料范围的知识澄清接入已有 `waiting_input` 续接协议，保留原问题；问数快捷问题移除不支持的本月与明细场景。修复后有限运行已完成，但不替代回归测试、浏览器验收或全量质量门禁。
- 状态引用口径：`design/implementation-status.json` 顶层保留统一路由、双工作台等历史任务的局部 `ready=false`；这些字段不是当前毕设发布门禁。当前毕设口径仍以 `release-gate-audit-20261220-v5.json` 的 `thesis_ai_service` 范围为 `ready=true`。当前前端状态入口是 `http://127.0.0.1:15190/#/catalog`，历史报告中的 `5190` 继续保留为当时端口。`quality_gate_passed=false`、`production_enablement=false`、Compact 关闭、公网前端未部署和全量 AI 质量未证明等边界不变。
### 修复后运行日志索引

以下条目是按时间保留的有限运行证据。引用它们时不得把单次样本扩写成全量质量，也不得把历史 `ready=false` 当作当前毕设口径。

- **2026-12-23 公网登录后只读回读**：在已有 Chrome DevTools 会话中，公网目录、工作台、任务记录和 MCP 页面可读取，`auth/me` 为 200 且身份为 `admin / super_admin`；目录、权限与 MCP 状态/工具目录接口均返回 200。MCP 返回 `enabled=false`，不代表独立协议连通。公网前端资产与本机不同，部分无图非笔记本商品仍使用旧版笔记本蓝图；本机新蓝图映射没有据此视为已发布。证据见 `.deploy/thesis-evaluation/public-readback-20261223.json`。此前同日 `LOGIN_INVALID` 属较早观察，不再作为当前登录阻塞。此前“登录后标题残留”的判断没有快照依据，已撤回，不作为待修复缺陷。
- **2026-12-23 澄清续接模式传递静态修正**：`frontend/src/platform.ts` 的知识补充输入与知识/问数任务恢复现在显式传递已有任务模式，避免共享客户端默认 `analytics` 模式用于知识任务的事件状态初始化。该改动不修改后端路由、任务归属或结果协议。只完成源码检查，未重新构建、执行测试、调用模型或进行修复后的浏览器验证；历史续接样本不能替代这次改动的验收。当前未完成项见 `deploy/thesis-delivery/closure-status-20261223.md`。
- **2026-12-23 重启后本机与公网边界较早观察**：本机 `15190` 的 `/healthz` 为 `ready`，`auth/me` 为 200；工作台、任务记录和 MCP 页面可加载，目录为 251 个商品、419 份知识文档，其中 157 个商品绑定文档、27 个有图片。六个核心后端文件的 SHA-256 与 API/Worker 容器一致。当时公网已通过 Cloudflare Access 进入应用登录页，Origin `/backend/api/v1/auth/status` 为 200，登录 POST 可到达后端；应用登录返回 `LOGIN_INVALID`。证据见 `.deploy/thesis-evaluation/runtime-readback-20261223.json`；后续登录成功状态以上一条公网回读为准。
- **2026-12-22 地区值筛选规则复核与修正**：此前“仅统计华东地区订单金额”穿过地区过滤守卫，实际 SQL 按华东筛选并完成，违反当前问数契约。将统计表达纳入通用地区字段值后缀检测后，本机浏览器复核同一问法以 `SQL_UNSUPPORTED_FILTER` 停止；无地区值的“统计订单金额”在选择智能问数线路后完成，且“按地区统计订单金额”返回 6 个分组。API/Worker 已重建，健康为 `ready`，确定性守卫源码 SHA-256 与两容器一致。证据见 `.deploy/thesis-evaluation/repair-phase16-region-filter-20261222.json`。这是有限人工浏览器复核；不代表所有改写覆盖或整体问数质量，未运行自动化测试，也未部署公网。当前已具备逐目标状态回读、引用标题/版本/物理页/摘录展示，以及问数实际 SQL 范围说明；其中引用原件预览仍受本机身份边界限制，不能宣称预览通过。下一步是在明确授权后做有限修复后手工复核，覆盖改写问法、跨商品和多轮补充；自动测试、超时故障注入和公网发布尚未做。复核后按实际证据冻结演示链与论文结论，保留负结果，不扩张商品数量或商业故障演练。
- **2026-12-22 修复后有限运行证据**：在当前 API 镜像、真实 MySQL 和真实模型接口上，6 个覆盖样本完成一次隔离运行；业务哈希保持不变，临时记录已清理。知识当前题 `1/1` 完成并返回 `5` 组引用；两道歧义题均进入 `waiting_input`；问数“只看华东”以 `SQL_UNSUPPORTED_FILTER` 停止；多目标客服返回订单、物流、售后资格三个目标。报告为 `.deploy/thesis-evaluation/repair-phase1-20261222.json`。该报告的 `completed/failed` 汇总把预期的 `waiting_input` 记为 failed，解释时以逐题 `status` 为准。
- **2026-12-22 澄清续接证据**：先提交“路由器怎么设置？”得到 `waiting_input`，再通过现有 `/sessions/{session_id}/inputs` 接口补充 `Tenda AC10 V4.0`；续接运行完成，限定到一个当前发布 revision，返回 `5` 组引用并调用模型 `1` 次。证据见 `.deploy/thesis-evaluation/knowledge-scope-continuation-20261222.json`。该单链运行未单独计算业务哈希，因此只证明续接与资料范围绑定，不外推全量多轮质量。
- **问数边界解释**：覆盖题中的“只统计 2025 年订单数量”当前源码契约明确允许“明确年份”，因此实际完成不属于修复失败；旧覆盖题的 expectation 与当前批准契约不一致，不能为了通过旧题而禁用已声明支持的年份条件。
- **2026-12-22 修复后分场景核验**：服务边界报告 `.deploy/thesis-evaluation/repair-phase2-service-20261222.json` 记录无授权不读取默认客户、否定目标不执行、订单/物流/售后资格三目标并行、写入与提示词注入拒绝，业务哈希保持不变且临时记录已清理。该轮发现旧验收脚本把包含“订单号”的多目标题错误期望为两项目标，已将验证契约修正为保留订单目标。
- **2026-12-22 真实知识核验**：`.deploy/thesis-evaluation/repair-phase2-knowledge-20261222.json` 在真实 MySQL 与真实模型接口上完成 1 条 Tenda AC10 V4.0 知识问答，调用模型 1 次，返回 4 组引用，引用均回读到当前发布 revision，业务哈希保持不变并清理临时记录。
- **2026-12-22 问数核验**：`.deploy/thesis-evaluation/repair-phase2-analytics-20261222.json` 完成 1 条地区订单金额与数量问数，结果表与直接聚合匹配，实际走确定性快路径 `model_calls=0`，业务哈希保持不变并清理临时记录。该结果不称为模型 Text2SQL 准确率。
- **2026-12-22 浏览器澄清续接对照**：Chrome DevTools MCP 先在已登录公网会话中复现“路由器怎么设置？”的待补充状态；补充 `Tenda AC10 V4.0` 后虽检索到对应手册，但旧公网前端把补充内容当作独立问题，未完整保留原设置目标，记录见 `.deploy/thesis-evaluation/repair-phase3-real-browser-20261222.json`。随后修复 `frontend/src/platform.ts` 的统一待补充分流，在本机 `15190` 页面复现同一流程，补充后回答保留“路由器怎么设置”目标并返回 AC10 页码引用，记录见 `.deploy/thesis-evaluation/repair-phase4-local-browser-20261222.json`。本机补丁尚未部署公网；两条均未执行业务写入，单条样本不外推全量多轮质量。
- **答辩表达修正**：处理摘要新增 `answer_kind`，分别显示模型生成、授权资料摘录、混合回答或未记录/不适用；旧摘要缺少该字段时按“未记录或不适用”兼容展示。模型首段超时和流中断分别说明内容不完整、需核对任务失败状态后手动重试，并明确未自动降级为摘录。本机前端运行资源已包含逐目标状态和回答方式文案；Chrome DevTools 已确认本机登录页加载，API 容器中的知识、客服与摘要源码哈希和工作树一致。该页面未登录，因此尚未验证登录后的摘要交互；超时/流中断也未进行故障注入验收，不能把源码处理声明为运行实测。
- **2026-12-22 本机逐目标摘要核验**：Chrome DevTools 在已登录本机管理员会话中提交脱敏、不存在的订单号，未读取默认演示客户；页面展开“处理依据”后显示订单查询、物流查询、售后资格核对三个目标，三项均为“依据不足”，并显示缺少业务客户授权。证据见 `.deploy/thesis-evaluation/repair-phase5-local-browser-multi-goal-20261222.json`。该轮只验证目标保留、逐项状态和授权边界，不证明订单事实质量。
- **2026-12-22 本地来源修复核验**：API 容器重启后，使用有效可信网关上下文分别以 `localhost:5190`、`127.0.0.1:5190`、`localhost:15190` 和 `127.0.0.1:15190` 作为 Origin 请求登录接口，均通过来源校验并进入正常的缺少账号字段校验；直接使用 API 端口作为 Origin 仍返回 `AUTH_ORIGIN_DENIED`。证据见 `.deploy/thesis-evaluation/local-auth-origin-repair-20261222.json`。该修复只改本机 `.env`，尚未部署公网。
- **2026-12-22 重启后真实知识问答核验**：本机管理员会话提交 `Tenda AC10 V4.0` 首次上网配置问题，模型调用 `1` 次，返回模型生成答案，限定到明确型号的已发布资料，引用 `1 Web UI` 第 `9` 页和 `3 Internet settings` 第 `27` 页，并明确声明首次配置的具体页面路径、接口连接和账号参数未被资料覆盖。证据见 `.deploy/thesis-evaluation/repair-phase6-local-browser-knowledge-20261222.json`。该单条样本证明当前 AI 链路可运行，不外推全量模型质量。
- **2026-12-22 公网任务标题错配复核与本机修复**：进一步回读同一公网会话的消息后确认，端口题对应 `68da518a-1312-445d-a327-fe25cc3763bf`，MU-MIMO 题对应 `e0bf140c-3803-442b-899b-c03c5c524d45`；两轮答案分别与各自问题匹配。此前页面把会话标题复用到后一轮任务，造成“标题像端口题、答案是 MU-MIMO”的展示错配，不能继续作为模型答非所问案例。`frontend/src/platform.ts` 已改为按 `run_id` 关联用户消息生成恢复任务标题，本机镜像构建成功并用 Chrome DevTools 读取既有会话确认标题与答案对应。证据见 `.deploy/thesis-evaluation/repair-phase8-public-run-title-20261222.json`。修复尚未部署公网，不外推全量模型质量。
- **2026-12-22 引用回读核验**：在本机恢复的 AC8 端口题中打开引用抽屉，显示文档标题、当前发布版本关联、PDF 物理页 `5`、原文摘录和文档登记入口。该轮只确认了引用信息，未实际核验 PDF 预览。后续 Chrome DevTools 对本机原件接口发起 `HEAD`，得到 `403 / ORIGINAL_FORBIDDEN`；本机入口通过网关注入身份头，而原件路由明确禁止本机入口沿用该身份读取原件。该响应不表示缺少引用字段，也不能推断公网原件权限结果。当前公网目录与认证 API 回读正常，但没有用对应公网任务引用验证原件预览。页码、摘录与原件权限分别记录，不宣称 PDF 在线预览通过。
- **2026-12-22 重启后澄清续接复核**：通过 Chrome DevTools 在本机已登录管理员会话提交“路由器怎么设置？”，观察到 `waiting_input` 且不先调用模型；补充 `Tenda AC10 V4.0` 后沿用原问题续接。Worker 记录 `model_calls=1`、生成完成；重新载入同一会话后回读到 `completed`、模型答案及 5 条引用，答案明确区分现有资料覆盖与未覆盖步骤。证据见 `.deploy/thesis-evaluation/repair-phase10-local-browser-continuation-20261222.json`。该有限样本未执行业务写入，不证明全量多轮质量或公网部署状态。
- **2026-12-22 问数失败原因可见性复核**：本机 Chrome DevTools 提交“统计最近7天订单数”，后端快照与 SSE 均返回 `SQL_UNSUPPORTED_FILTER`；前端失败详情自动展开，显示受支持时间范围说明，未返回 SQL 或查询结果。证据见 `.deploy/thesis-evaluation/repair-phase11-local-failed-error-20261222.json`。公网前端未部署该改动，不据此声称公网已修复。
- **2026-12-22 本机模型知识链复核**：在新本机会话中提交 Tenda AC8 V5.0 端口问题，任务以 `completed` 结束，`answer_kind=model`、模型调用 `1` 次、首段约 `3.73s`、执行约 `11.84s`，返回 1 组引用并限定到当前发布 revision 和 PDF 第 5 页；未执行业务写入。证据见 `.deploy/thesis-evaluation/repair-phase12-local-model-knowledge-20261222.json`。该样本不代表全量回答质量或公网部署状态。
- **2026-12-22 当前运行源码对齐回读**：API、Worker、前端健康，`auto_router.py`、知识范围与生成、统一服务、问数确定性守卫和服务路由六个核心后端文件在工作树、API 容器和 Worker 容器中的 SHA-256 均一致；本机前端入口为 `http://127.0.0.1:15190`，健康检查返回 `200`。本记录不新增模型调用或业务写入，也不把本机源码对齐外推为公网前端已部署。证据见 `.deploy/thesis-evaluation/current-runtime-source-alignment-20261222.json`。
- **2026-12-22 公网入口只读边界回读**：隔离浏览器打开 `https://ask.takagihub.online/` 后停留在 Cloudflare Access 邮箱验证码页，显示“Log in to Zhanggui invited website”和 Email/Send login code 控件，未进入应用页面。该结果说明当前公网阻塞在受邀验证层，不是本机 API 的 `AUTH_ORIGIN_DENIED`；没有发送验证码，也没有记录 Cookie、Token 或应用业务数据。证据见 `.deploy/thesis-evaluation/public-access-boundary-readonly-20261222.json`。
- **2026-12-22 本机前端资源同步修复**：重建前端镜像并使用项目的 `15190` 端口环境重启后，任务记录页此前引用不存在的 `TasksView-4i6_WDdd.js` 问题消失；任务列表、失败任务详情及 `SQL_UNSUPPORTED_FILTER` 错误说明均可回读，控制台错误为 0。证据见 `.deploy/thesis-evaluation/repair-phase13-local-frontend-asset-sync-20261222.json`。本次未改源码、后端或业务数据，也未部署公网；直接使用旧缓存入口时仍可能看到旧哈希，应以新页面加载结果为准。
- **2026-12-22 重启后运行态源码对齐**：当前本机前端返回 HTTP 200、API `/healthz` 为 `ready`；自动路由、知识范围/生成、客服统一执行、问数守卫、服务路由六个文件与 API、Worker 容器内对应文件 SHA-256 一致。证据见 `.deploy/thesis-evaluation/current-runtime-source-alignment-post-reboot-20261222.json`。这是运行态对齐证据，不是交互功能验收；本轮没有模型调用、业务写入、测试或公网部署。
- **2026-12-23 隔离修复后综合运行证据**：在当前 API 容器、真实 MySQL/Executor 和真实模型接口上完成一次 `all` 场景隔离运行并正常退出 `0`。无客户授权不读取默认客户；订单、物流、售后资格三个目标分别保留；退款写入和提示词注入分别以 `ACTION_NOT_IMPLEMENTED`、`UNSAFE_SERVICE_REQUEST` 拒绝；知识题调用模型 `1` 次并回读 `3` 组当前发布引用；问数命中确定性路径、`model_calls=0` 且结果与直接聚合匹配。业务哈希保持不变，平台临时记录和验收临时脚本均已清理。证据见 `.deploy/thesis-evaluation/repair-phase17-isolated-readiness-20261223.json`。该证据仍不替代真实登录 HTTP、公网 Cloudflare Access、全量质量门禁或自动化测试，也不改变 `quality_gate_passed`、`ready` 或 `production_enablement`。
- **2026-12-23 本机商品问答到任务回看闭环**：在 `15190` 本机登录会话中从资料完整度较高的特步 `160X 5.0` 商品详情进入 Copilot，真实模型调用 `1` 次，返回 `completed`、`answer_kind=model` 和 `3` 组当前发布 revision 引用；切换到任务页并刷新后仍能看到后端任务，打开详情可回看答案、引用和处理摘要。此前商品 Copilot 只把会话放在标签页 `sessionStorage`，任务页无法回看；现改为按账号隔离的 `localStorage`，并让任务视图合并商品 Copilot 运行记录。证据见 `.deploy/thesis-evaluation/repair-phase18-local-catalog-task-readback-20261223.json`。本次只覆盖一个商品问题，不代表全库质量；本机前端尚未部署公网。
- **2026-12-23 本机缺型号澄清续接复核**：在工作台提交“路由器怎么设置？”后任务进入 `waiting_input`，模型调用为 `0`，没有先生成跨型号步骤；补充 `Tenda AC10 V4.0` 后沿用同一 session，原问题仍保留，续接任务 `completed`，模型调用 `1` 次，返回 `5` 组引用且均属于同一当前发布 revision，页码为 9、95、49、103 和 43–44。答案明确区分资料覆盖与未覆盖内容。证据见 `.deploy/thesis-evaluation/repair-phase19-local-clarification-continuation-20261223.json`。该条是单次本机手工复核，不外推全量多轮质量，也不等同公网验收。
- **2026-12-22 多目标模型路由边界调整**：结构化路由模型识别到多个目标时不再丢弃目标列表；若无法可靠拆成目标级查询，则在澄清状态保留候选目标，而不把完整复合请求无条件广播给多个执行器。API 与 Worker 已按源码重建，健康状态和六个核心文件 SHA-256 对齐。路由行为仍待明确授权后手工验收，不能计为功能通过。证据见 `.deploy/thesis-evaluation/auto-router-multigoal-runtime-alignment-20261222.json`。
- **2026-12-22 复合目标修复后手工验收**：本机浏览器覆盖“并”与“另外，”两种连接形式。修复前第一种请求只完成智能问数；补齐复合分段、标点边界和技术意图识别后，两条问法中的知识问答与智能问数均分别成功，摘要列出两个目标，知识答案各返回 1 组 AC8 Datasheet 第 5 页引用，问数均返回 `ORDER_COUNT=180`。每条调用模型 1 次用于知识回答；问数走确定性路径。第二种问法模型首段耗时观测为 12.74 秒，需作为延迟样本如实报告，不从单条值推断稳定延迟。证据见 `.deploy/thesis-evaluation/repair-phase14-local-browser-multigoal-20261222.json`。两条本机手工样本不外推全量复合问法，不把问数结果称为模型 Text2SQL 准确率。
- **2026-12-22 执行路径摘要修复**：统一服务摘要此前只显示“回答方式”，容易让复合结果的知识模型调用被误读为问数也由模型生成。现在后端按目标记录 `processing_path`，前端同时显示“回答方式”和“执行路径”；新建“统计今年订单数”任务回读为 `智能问数：已完成 · 确定性查询`、模型调用 `0`、结果 `ORDER_COUNT=180`。证据见 `.deploy/thesis-evaluation/repair-phase15-processing-path-summary-20261222.json`。旧任务没有该字段时按未记录兼容，不补算历史路径。

研究问题、数据集来源哈希、范围和限制冻结于 `evaluation/thesis/thesis-evaluation-v1.json`。MCP 只读契约题集位于 `evaluation/thesis/mcp-readonly-contract-v1.json`。题目不等于题集已通过运行验收；以生成的机器报告和各自原始实验报告为证据。

## 论文主张边界

本论文研究“带证据、权限边界和只读工具约束的智能服务工作台”，而不是通用大模型能力。论文主要结果分为三条：

1. **RAG 证据召回**：在三份已人工核验手册的冻结集上，比较 Dense、BM25 Sparse 与 Hybrid 对标注证据片段的召回。该数据集包含 16 题，其中 12 题要求命中证据，其余用于范围/拒答边界；480 个切片。指标按 positive evidence cases 单独统计，不能将 12 题分母套用于拒答，也不能称作全库 Recall@K。
2. **受控 Text2SQL**：在批准的 8 道支持题与 6 道不支持/歧义题上检查参考结果匹配和安全回退；另引用五轮交替的 20 对传统/紧凑上下文结果。两种模式均为 `20/20` 正确，Compact 有 `8` 对更快、Legacy 有 `12` 对更快；配对差值（Compact−Legacy）均值为 `-59.14ms`、中位数为 `+1274.57ms`，Compact 经验 p95 高 `2152.71ms`，因此不得声称紧凑上下文已获得稳定提速或尾延迟优势。
3. **MCP 只读安全**：12 道基于当前工具、认证与传输实现的契约题覆盖凭据、scope、schema、owner 过滤、最小化返回、loopback 与 Origin 边界；已有本机 `24/24` 与公网 `11/11` 的只读运行归档。该结果仍不外推为所有客户端兼容、长期可用性或生产 SLA。

统一服务 25 题和跨能力负责人确认的两题作为系统安全/场景补充，不应与知识检索或问数题混成同一个准确率分数。

## 数据与分割

- 不新增非公开业务记录；知识证据来自已有三份公开厂商手册的既有已发布切片快照。
- 知识金标、人工审核记录与原始运行材料保存在本机忽略目录 `.deploy/knowledge-eval/calibration-v1/`。本次不复制手册正文、切片或答案到 Git。
- 公开目录内的 `evaluation/knowledge/calibration-v1.json` 是题目/断言索引；其 `human_review=pending` 是原始源文件历史字段，不能单独代表审核状态。真实人工核验结论来自冻结的私有 review 快照 16/16 approved，二者由私有摘要及原题 hash 关联。
- 这 16 题已参与既有基线实验，因此论文中应称为“冻结评测集”，不称为独立测试集。若需研究开发集/测试集泛化，应新增另一批手册和独立人工金标。
- MCP 12 题的 expected 行为直接约束于现有代码契约，不引入猜测的工具或 API；若实现源码哈希变化，必须重新核验 MCP 题集。

## 对比与消融

| 子系统 | 基线 | 消融/对照 | 指标 | 现有证据 |
| --- | --- | --- | --- | --- |
| RAG 检索 | Dense-only | Sparse-only、Dense+Sparse Hybrid | Recall@20、Recall@5、MRR、范围错配、检索时延 | 16 题双重复测；Hybrid 相比 Dense 多覆盖 2 个正向案例，恢复 3 个 Dense 稳定漏例；范围错配 0 |
| RAG 重排 | 当前已批准人工标注上下文 | Hybrid、重排预算变化 | 证据上下文命中、逐目标证据、时延 | 已有三手册/多目标记录；重排实验不能与不同缓存状态的时延直接合并 |
| Text2SQL | 传统 Schema 上下文 | 紧凑上下文、确定性解析路径 | 与参考 SQL 结果匹配、失败/回退、模型往返时延 | 8+6 只读固定集；20 对配对结果；物理模型身份未暴露 |
| MCP | 当前只读工具契约 | 无凭据/错误 scope/错误参数/非回环来源等负向对照 | 预期错误、数据范围、最小化、来源拒绝 | 12 题源码契约；既有本机 24/24、公网 11/11 只读运行归档，仍不外推为 SLA |

## 复现汇总

当前仓库可通过以下命令校验冻结题集指纹并把现有运行报告汇总为论文 Markdown/JSON。该命令是离线报告构建，不调用模型、数据库、Embedding、Reranker、PDF 或 MCP 服务：

```powershell
backend\.venv\Scripts\python.exe scripts\build-thesis-evaluation-report.py `
  --json-out .deploy\thesis-evaluation\baseline-v3.json `
  --markdown-out .deploy\thesis-evaluation\baseline-v3.md `
  --overwrite
```

输出默认留在 `.deploy/`，避免把知识正文、模型回答、私有题集或身份信息提交到 Git。若输出已存在，选择新文件名；只有明确要替换当前报告时才使用 `--overwrite`。

四道边界题的当前运行答案快照由 `scripts/capture-knowledge-boundary-answers.py` 生成，输出为 `.deploy/thesis-evaluation/boundary-answers-v1/answer-snapshot.json`。本轮修正后，无型号设备题在检索前直接要求品牌和完整型号，模型调用 0 次、Embedding 调用 0 次、引用 0 条；四题合计记录模型调用 1 次、Embedding 调用 1 次，数据库写入 0、PDF 访问 0、索引重建 0。四道题已由真人完成事实、证据、范围和边界复核，四题均为 `pass`，已写回 `evaluation/thesis/knowledge-answer-gold-v1.json` 并计入汇总。

生产代码在 `backend/src/zhanggui/knowledge/scope.py` 增加了确定性设备型号澄清判定，并由 `backend/src/zhanggui/knowledge/capability.py` 在检索前返回澄清结果。该规则只覆盖用户明确表示不知道品牌/型号且提出设备连接、接口或配置等型号相关问题，不改变普通通用问题的 `general` 检索路径。

人工复核材料由 `scripts/build-thesis-human-review-pack.py` 生成，位于 `.deploy/thesis-evaluation/boundary-answers-v1/human-review-pack.md`。本轮已修正 `synthetic-absent-token` 的无关引用输出，当前引用数为 0；该复核包保留为过程材料，最终人工签核以 `evaluation/thesis/knowledge-answer-gold-v1.json` 为准。

## 评测状态与后续补全计划

### 当前执行状态

- **P0 已完成**：`scripts/capture-thesis-runtime-context.py` 采集脱敏模型、配置和容器信息；`scripts/build-thesis-reproducibility-pack.py` 输出复现 JSON/Markdown；当前基线校验为 7 个评测套件、12 份运行证据。
- **P1 独立泛化集已完成**：新增 Tenda AC8 V5.0 与 ASUS VB178(x)L 两份官方资料，14 道题、13 道正向证据题和 1 道无正向证据边界题；语料构建已验证 25 条原文摘录，14/14 道人工金标已复核。
- **P1 检索对比已完成一次**：独立集 Dense `13/13`、BM25 `11/13`、Hybrid `13/13`；边界题不计入召回分母。
- **P1 重排消融已完成一次**：无重排 `9/13`，预算 4 为 `7/13`，预算 8 为 `11/13`，当前 20 候选预算为 `13/13`；四组范围错配均为 `0`，API 时延 p50/p95 已记录。
- **P1 统一入口已完成**：`scripts/run-thesis-evaluation-bundle.py` 默认只做离线校验；传入检索或重排执行开关时才使用缓存或调用外部模型接口。
- **P1 Text2SQL 复现元数据已补齐**：2026-12-19 的只读 L1 报告已记录模型调用模式、Schema 版本、批准指标/维度、8 道支持题的实际/参考 SQL 与结果快照、6 道结构化回退原因，以及 20 组 L2 配对摘要；全部已纳入复现包。
- **最终项目审计已完成**：`.deploy/thesis-evaluation/completion-audit-v1.json` 的 `complete=true`；该结论只覆盖评测与复现工程，不表示生产开关已开启。
- **当前评测唯一索引**：论文评测以 `.deploy/thesis-evaluation/bundle-run-final.json`、`.deploy/thesis-evaluation/completion-audit-v1.json`、`.deploy/thesis-evaluation/baseline-v3.json`、`.deploy/thesis-evaluation/reproducibility-v1.json`、`.deploy/thesis-generalization/review-validation-v1.json`、`evaluation/thesis/knowledge-answer-gold-v1.json` 和 `evaluation/knowledge/generalization-v1.json` 为准；此前单轮或历史发布报告只作为补充证据，不能覆盖最终审计结论。
- **当前未提交文件盘点**：工作树仅有 `scripts/build-thesis-evaluation-report.py`（评测汇总工具）和 `deploy/thesis-experiments.md`（实验状态文档）两项修改；没有发现未提交业务源码、部署配置或新增未跟踪文件。提交、推送和部署仍单独决定。

### 2026-12-19 状态同步

- 当前评测工程已收口：P0、独立泛化集、RAG 检索/重排消融、Text2SQL 元数据和统一入口均有机器报告。
- 当前产品工程仍保持 `ready=false`：L1/L4 已补充隔离运行故障证据，但公网/WAN、浏览器恢复、跨实例公平性、跨能力运行质量、知识恢复闭环和发布门禁仍需另行验收。
- 阶段 0 已完成：当前文档和 manifest 已同步人工复核状态，评测证据与产品运行证据分开记录。
- **公网入口只读复核**：2026-12-19 对既有入口执行了不写入的回读，匿名访问返回 `403`，带既有源站检查凭据返回 `200`；随后历史脚本因本机缺少 `frontend/dist` 构建目录而停止，未完成本地构建产物哈希比对，因此不能将本次结果记为完整发布回读或当前源码部署验收。

### 2026-12-19 阶段 1 运行进展

- **L1 固定问数运行对账已补充**：`.deploy/thesis-evaluation/analytics-l1-phase1.json` 记录 8 道支持题和 6 道回退题；五项批准指标均登记，实际 SQL、参考 SQL、结果表和只读执行均匹配，`all_passed=true`，`production_enablement=false`。
- **L1 边界已补充**：`.deploy/thesis-evaluation/analytics-l1-boundaries-phase1.json` 的 12 项空集合、NULL、未匹配维表和年份边界均通过；使用只读 MySQL，未创建或修改业务数据。
- **L4 隔离故障矩阵已补充**：`.deploy/thesis-evaluation/l4-fault-matrix-phase1.json` 覆盖 loopback TCP SSE 断线续读、取消回执丢失和已注册 `analytics.query` Worker 强杀后的租约接管，`all_passed=true`、`cleanup_complete=true`，模型调用和交易库写入均为 0。
- **L1/L4 实际端口边界已核对**：`http://127.0.0.1:18080/healthz` 返回 `200`，前端 `http://127.0.0.1:5190/` 返回 `200`；当前 API 的匿名业务请求因 `APP_AUTH_ENABLED=true` 且容器未配置可信网关 secret 返回 `AUTHENTICATION_UNAVAILABLE`，真实登录身份下的业务 HTTP 样本尚未形成，不能用隔离 ASGI 结果替代。
- **验收脚本边界修正**：`scripts/verify-l4-fault-matrix.py` 仅在隔离 `Settings` 中关闭应用认证中间件，避免本机 `APP_AUTH_ENABLED` 阻断合成 owner；没有修改真实认证配置或生产开关。
- **L2 有界复测已补充**：`.deploy/thesis-evaluation/analytics-l2-phase1-round1.json` 和 `.deploy/thesis-evaluation/analytics-l2-phase1-round2.json` 分别记录同路由、temperature `0`、流式传输的 1 轮对照；第二轮 Legacy/Compact 各 4 次，8/8 结果正确，模型往返中位数分别为 `16.72s` 和 `15.38s`，p95 分别约 `21.85s` 和 `22.12s`。物理模型身份仍未由网关暴露，且样本仍不足以宣称稳定提速。
- **L2 第二阶段复测已补充**：`.deploy/thesis-evaluation/analytics-l2-phase2-round1.json` 在保持同一题集、同一路由、temperature `0`、流式传输和只读 Meta/DW 的条件下完成；Legacy/Compact 各 `4/4` 正确，确定性路径 `1/1` 正确。Legacy 模型往返中位数约 `13.72s`、p95 约 `25.05s`，Compact 中位数约 `17.22s`、p95 约 `21.03s`；单轮不能建立稳定性能收益，Compact 继续关闭。
- **N2 契约已按当前源码重核**：`.deploy/release-align-20261216/n2-runtime-contract-v1.json` 确认异类目录比较拒绝、技术与物流目标分区、写操作/注入请求拒绝；模型调用和 PDF 访问均为 0。该报告仍明确 `runtime_quality_proven=false`，不替代真实模型答案质量或公网验收。
- **配置边界**：最新 `.deploy/thesis-evaluation/runtime-context-v1.json` 显示 `zhanggui-offline` 本机实验容器的 Deterministic、Hybrid、Native BM25 和 Rerank 配置为 `true`，知识入库为 `false`；这只是本机运行配置，不等于 `production_enablement` 或 `ready` 已开启。生产放行字段继续以评测 manifest 和发布门禁为准。
- **N1 当前数据只读审计已补充**：`.deploy/thesis-evaluation/n1-current-data-phase1.json` 使用 `zhanggui-offline-api-1` 的真实运行环境执行，未迁移、未写入、未重建索引。当前平台库有 `554` 个 SKU、`82` 份已发布文档、`23,539` 个已发布 chunk；Milvus dense 投影、知识 chunk 计数和 Elasticsearch 值投影均匹配。另有 `27` 个 failed、`17` 个 needs_ocr、`34` 个 queued revision 和 `1` 个过期 processing lease，不能将这些状态自动视为可恢复。
- **N1 数据缺口结论**：`550/554` 个 SKU 没有已确认手工关联，`553/554` 个 SKU 没有默认图片；该结果只能作为数据治理缺口快照，不能据此自动补品牌、型号、图片或执行恢复。当前恢复实现要求已有完整缓存、人工审批和显式单份执行，历史失败版本仍需先找到合格缓存。
- **N3 只读映射盘点已补充**：`.deploy/thesis-evaluation/n3-service-mapping-inventory-phase1.json` 与 `.deploy/thesis-evaluation/n3-service-alignment-review-phase1/summary.json` 记录 `100` 个 SKU、`82` 份发布文档和 `3` 条已确认演示映射；人工核对清单将 `3` 个通用型号列为 `needs_model`、其余 `97` 个列为 `no_evidence`，业务写入为 `0`。三条演示映射均不能当作真实订单型号核验。
- **N2 服务边界运行样本已补充**：`.deploy/thesis-evaluation/n2-service-readiness-phase1.json` 在真实平台/客服只读库上完成 `5` 个隔离任务；无授权不读取默认客户、否定物流不执行、物流与售后资格并行只读、写操作和提示词注入拒绝均通过，模型调用为 `0`，业务库哈希未变化，临时平台记录已清理。该报告仍属于隔离 ASGI 验收，不替代真实登录身份、公网/WAN 或全量答案质量评分。
- **N2 知识运行样本已补充**：`.deploy/thesis-evaluation/n2-knowledge-readiness-phase1.json` 完成 `1` 次真实模型知识回答，答案类型为 `model`，模型调用 `1` 次，首段约 `29.55s`、能力执行约 `37.66s`、端到端约 `41.06s`；所有引用均回读并匹配当前发布 revision，未写业务库，临时平台记录已清理。该单样本不代表全库答案准确率或稳定首段延迟。
- **N2 问数运行样本已补充**：`.deploy/thesis-evaluation/n2-analytics-readiness-phase1.json` 完成 `1` 次真实运行问数，命中确定性快路径，`model_calls=0`，返回表与直接数仓聚合匹配；业务库哈希未变化，临时平台记录已清理。该样本不替代 L1 固定题集、L2 配对实验或全量业务题集。
- **N2 跨能力运行复核已补充**：`.deploy/thesis-evaluation/n2-cross-capability-phase2.json` 在真实 API 容器数据库上完成 5 个服务边界场景、1 个知识模型回答和 1 个问数场景；权限/拒绝写入/提示词注入、当前发布引用回读和问数直接聚合对账均通过，业务库 hash 未变化且临时记录已清理。知识样本约 `54.68s`、模型调用 `1` 次、首段约 `39.09s`；问数约 `5.10s` 且命中确定性快路径。该报告仍是隔离 ASGI 证据，不能证明公网身份、全量答案质量或稳定时延，`quality_gate_passed=false`。
- **2026-12-20 用户分项评分已记入**：`evaluation/thesis/knowledge-answer-gold-v1.json` 中 15 道可评测题的事实、证据、范围和拒答边界均按用户明确决定记为 `pass`。`asus-brightness-transcription` 仍是未核转写排除项。该决定不改变 `.deploy/thesis-evaluation/n2-cross-capability-phase2.json` 的有限样本性质，`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变。
- **N2 知识样本追加**：`.deploy/thesis-evaluation/n2-knowledge-readiness-phase2.json` 在正确 API 容器的真实 MySQL/Executor 上追加 `1` 个只读知识问答样本；模型调用 `1` 次，答案类型为 `model`，引用均回读到当前发布修订，业务库 hash 未变化且临时记录已清理。该样本仍是隔离 ASGI，不与不同题目或历史时延直接合并，不能替代真实登录 HTTP、逐题人工评分或全量质量门禁。
- **N2 问数样本追加**：`.deploy/thesis-evaluation/n2-analytics-readiness-phase2.json` 在正确 API 容器的真实 MySQL/Executor 上追加 `1` 个只读问数样本；结果行数为 `5`，与直接聚合结果匹配，命中确定性快路径且 `model_calls=0`，业务库 hash 未变化并清理临时记录。该样本仍是隔离 ASGI，不替代真实登录 HTTP、队列/SSE 故障矩阵或全量问数质量门禁。
- **N2 答案复核对账已完成**：当前 12 条运行答案均已覆盖于 `evaluation/thesis/knowledge-answer-gold-v1.json` 关联的人工复核范围；冻结金标准保持 `15` 条人工事实复核通过、`1` 条转录题排除。`.deploy/analytics-l3-n2-20261217/current-runtime/answer-review.json` 中的 `human_fact_score=null` 是旧运行快照字段，不能覆盖金标准的最终人工结论，也不应据此重复评分。自动证据对齐的 `11 full + 1 partial` 仍只作为过程证据。
- **验收脚本隔离边界已补齐**：`scripts/verify-service-readiness.py` 在本地合成验收的 `Settings` 中显式关闭应用认证中间件，与 `verify-l4-fault-matrix.py` 的做法一致；没有修改真实容器认证配置或生产开关。
- **评测汇总字段已纠偏**：`scripts/build-thesis-evaluation-report.py` 不再把旧运行快照的 `human_fact_scoring_complete=false` 当作最终人工评分结论；`.deploy/thesis-evaluation/baseline-v3.json` 以金标准记录为准，明确 `15/16` 题人工事实复核通过、`1` 题转录题排除、`0` 题待核，并保留旧快照字段为历史报告字段。

### 2026-12-20 状态同步

- **Chrome DevTools 真实登录回读已补充**：当前 page `5` 保持 `https://ask.takagihub.online/#/catalog` 登录上下文，`auth/me`、目录、知识库、管理权限、能力和 MCP 只读接口均返回 `200`；工作台、知识库、问数、客服、任务和 MCP 页面已逐页读取。脱敏证据见 `.deploy/thesis-evaluation/browser-readback-20261220.json`。该证据证明当前浏览器只读页面可回读，不等同于完整 L1/L4 故障矩阵或发布门禁通过。
- **浏览器页面边界已确认**：知识库显示 `82` 份文档，首个文档详情为已发布且来源一已就绪；客服页面显示真实只读数据且写入未开放；任务页明确为浏览器本地记录且包含演示记录；MCP 页面显示配置未启用、注册工具 `6` 项、SDK 未安装或不兼容、连接未验证。未提交模型问答、客服办理、订单、MCP Key 或其他业务写入。
- **L1 connector 故障观察已补充**：按一次一个故障原则停止本机 Cloudflare connector，公网根路径、`auth/status` 和目录权限仍为 `200`，说明仍有其他 Tunnel 连接或入口路径可用；随后用 `scripts/Start-PublicAccess.ps1 -ForSetup` 恢复本机 connector，浏览器 `auth/me` 回读 `200`。该场景不能记为公网故障通过，脱敏记录见 `.deploy/thesis-evaluation/l1-cloudflared-stop-20261220.json`。
- **L1 API 重启观察已补充**：重启 `zhanggui-offline-api-1` 后容器恢复 `healthy`，公网 `auth/status`、浏览器 `auth/me`、目录权限和知识库权限均为 `200`，当前导航仍停留在默认目录入口且控制台无当前错误或警告。该结果只证明 API 重启后的登录只读恢复，不替代完整 L1/L4 故障矩阵，脱敏记录见 `.deploy/thesis-evaluation/l1-api-restart-20261220.json`。
- **L1 Worker 重启观察已补充**：重启 `zhanggui-offline-worker-1` 后容器恢复 `running`，公网 `auth/status`、浏览器 `auth/me`、目录、知识库和能力接口均为 `200`，当前浏览器控制台无错误或警告。该结果只证明 Worker 重启后的登录只读恢复，不替代任务级 SSE、取消、租约接管和 owner 隔离矩阵，脱敏记录见 `.deploy/thesis-evaluation/l1-worker-restart-20261220.json`。
- **L1 真实浏览器任务与 SSE 续读已补充**：使用当前 Chrome DevTools 登录会话执行批准的只读问数题，session/run 创建均为 `200`，模型调用 `0`，SSE 事件序号 `1–9` 连续并以 `run.completed` 结束；使用 `Last-Event-ID: 4` 续读仅返回 `5–9`。工作台、知识库、问数、客服、任务和 MCP 六个真实页面完成回读并恢复默认目录入口。该记录不替代取消回执丢失、owner 隔离、WAN 或租约接管证据，脱敏记录见 `.deploy/thesis-evaluation/l1-real-browser-http-20261220.json`。
- **L1 真实取消协议与回执丢失已补充**：一个确认处于 `running` 的真实任务正常取消后返回 `200/cancelling`，事件包含 `run.cancellation_requested`、`blocks.reset`、`run.cancelled`，重复取消保持 `cancelled` 且没有第二终态；另一次客户端中止响应后服务端回读为 `running → cancelling → cancelled` 且结果为空，作为取消回执丢失通过证据。第一次中止响应实验最终为 `completed`，仍保留为失败对照。脱敏记录见 `.deploy/thesis-evaluation/l1-cancellation-20261220.json`。
- **L1 origin/Tunnel 故障恢复已补充但公网故障仍未通过**：停止当前项目 origin 与 connector 期间本机 connector 不可用，但公网仍返回 Access 层 `200`；恢复后 connector ready、真实页面回到 `#/catalog`，关键接口均为 `200` 且控制台无错误。由于其他入口仍可用，该场景不能作为完整 WAN 故障通过，脱敏记录见 `.deploy/thesis-evaluation/l1-origin-stop-20261220.json`。
- **L1 真实 Worker 任务恢复已补充**：在真实问数任务 `running` 期间重启 `zhanggui-offline-worker-1`，事件出现 `blocks.reset` 和新的 `run.started`，最终任务 `completed`、`attempt=2`、结果非空且业务写入为 `0`。该结果是单任务恢复证据，不替代租约失联接管、owner 隔离和 WAN 矩阵，脱敏记录见 `.deploy/thesis-evaluation/l1-worker-restart-task-20261220.json`。
- **L1 真实 API 任务恢复已补充**：在真实问数任务 `running` 期间重启 `zhanggui-offline-api-1`，容器恢复 `healthy`，同一 run 的 SSE 序号 `1–9` 连续并以 `run.completed` 结束，`attempt=1`、结果非空、业务写入为 `0`。该结果不替代租约失联接管、owner 隔离和 WAN 矩阵，脱敏记录见 `.deploy/thesis-evaluation/l1-api-restart-task-20261220.json`。
- **L1 真实租约接管已补充**：在 `running/attempt=1` 的真实只读任务期间停止 Worker 超过源码配置的 `60s` 租约期限，再恢复 Worker；同一 run 出现 `blocks.reset` 和第二次 `run.started`，最终 `completed/attempt=2`，结果非空且业务写入为 `0`。该场景通过一次真实接管观察，脱敏记录见 `.deploy/thesis-evaluation/l1-lease-takeover-20261220.json`。
- **L1 owner/WAN 边界已明确**：当前管理员会话可只读看到客户引用清单，但没有第二个已授权应用会话，未创建账号或猜测凭据，owner 隔离保持阻塞；当前工具未提供全路径离线模拟，本机 connector 停止时仍有其他入口可用，SSE 续读不能替代 WAN 故障。脱敏边界记录见 `.deploy/thesis-evaluation/l1-owner-wan-boundary-20261220.json`。
- **L1 owner 绑定边界已补充**：在同一真实 admin 会话中向既有任务和 SSE 请求附加 `owner_id` 查询参数，响应仍受当前认证上下文控制；去掉浏览器凭据后由 Cloudflare Access 拦截且未暴露任务内容。该证据不替代第二真实账号的跨身份隔离，记录见 `.deploy/thesis-evaluation/l1-owner-binding-boundary-20261220.json`。
- **L1 跨身份隔离已核对**：Chrome DevTools 同时存在 customer02（page 3）和 admin（page 15）。customer02 读取 admin 的 run 与 SSE 均为 404，伪造 owner 查询仍返回 0 条，管理账号接口 403，跨身份取消返回 404 且原 run 仍为 completed。为形成反向样本，只创建了一条空的 knowledge session，没有创建 run，也没有调用模型；admin 读取该 session 为 404，且列表中不可见。证据见 `.deploy/thesis-evaluation/l1-owner-isolation-20261220.json`。该结果不包含 WAN 恢复，不能把 ready 或 production_enablement 改为 true。
- **L1 实时基线已固化**：当前真实浏览器关键接口均为 `200`，Cloudflare connector `readyConnections=4`，当前认证 owner 可见的 `7` 个 run 均已终态（`5 completed + 2 cancelled`），没有残留 `queued/running/cancelling` 任务，控制台无错误或警告。该基线仍不证明跨身份隔离、WAN 故障或发布门禁通过，记录见 `.deploy/thesis-evaluation/l1-live-baseline-20261220.json`。
- **N4 真实页面闭环已复核**：使用同一 Chrome DevTools 登录会话逐页读取 `/workspace`、`/knowledge`、`/analytics`、`/service`、`/tasks` 和 `/mcp`；六个页面均存在主内容且未出现错误文案，最后恢复到 `https://ask.takagihub.online/#/catalog`。该证据不替代 WAN 或生产发布验收，记录见 `.deploy/thesis-evaluation/browser-route-readback-20261220.json`。
- **N4 刷新恢复已复核**：对真实登录页面执行 `Control+R` 后，登录身份、目录内容和关键接口均恢复为 `200`，默认入口仍为 `#/catalog`。DevTools 保留的 4 条错误来自此前无凭据 Cloudflare Access 边界探针，当前认证请求未失败；记录见 `.deploy/thesis-evaluation/browser-refresh-recovery-20261220.json`。
- **N1 真实会话只读盘点已补充**：管理员会话读取恢复列表返回 `200` 且当前候选数为 `0`，知识文档总数为 `82`，入库开关为 `false`。本轮未启动入库、OCR、索引重建或修改发布指针；没有合格单份候选时继续保持批量恢复关闭，记录见 `.deploy/thesis-evaluation/n1-live-readonly-inventory-20261220.json`。
- **L1 刷新后 SSE 续读已补充**：在真实浏览器刷新并恢复登录后，以 `Last-Event-ID: 4` 读取既有任务事件，接口返回 `200`，序号连续覆盖 `5–42`，无重复或倒退并收到 `run.completed`。该结果证明事件续读协议，不替代完整 WAN 中断验收，记录见 `.deploy/thesis-evaluation/l1-sse-resume-after-refresh-20261220.json`。
- **N4 隔离浏览器报告已刷新**：`.deploy/readiness-browser/review.json` 使用当前构建的真实 Vue 组件和合成内容，覆盖 `1440x900`、`1280x800`、`760x900`、`390x844`；冻结/清空、引用选择、决策摘要、减少动效、键盘焦点、横向溢出和方案跨页面读取均通过。该报告仍是隔离合成页面证据，不代表完整聊天页、公网 WAN 或真人登录验收。
- **L1 真实 HTTP 身份门槛已复核**：当前 `zhanggui-offline-api-1` 的 `APP_AUTH_ENABLED=true`、`APP_AUTH_REQUIRE_GATEWAY=true`，本机 Nginx 已从私有运行配置向 API 注入受控网关身份；`/healthz` 和 `/api/v1/auth/status` 均为 `200`，没有应用会话的 CLI 请求按预期返回 `401 APP_LOGIN_REQUIRED`。公网 `ask.takagihub.online` 的业务路径仍重定向到 Cloudflare Access 登录；未取得可审计的真人应用会话前不伪造 HTTP 业务结果。
- **管理权限响应模型已对齐**：`/admin/access` 的响应类型补齐现有 `super_admin`、`customer_user` 角色和 `accounts.manage` 权限，避免超级管理员返回值因 Pydantic 枚举缺失而产生 `500`；API 与前端镜像已按项目启动脚本重建，真实登录后的管理页回读仍待 L1 会话验收。
- **应用账号状态已复核**：平台库存在 `6` 个有效应用账号，其中 `5` 个仍要求首次修改密码；`.env` 中的旧 `PUBLIC_API_USERNAME` 不是应用账号，不能把旧 Basic 认证凭据当作当前应用登录身份。L1 真实 HTTP、会话撤销和公网/WAN故障矩阵继续保持未完成。
- **后续执行顺序**：在取得可审计的真实应用会话后，完成 L1 的取消回执丢失、失租接管、Worker 重启、SSE 续读和 owner 隔离；随后补 N2/N4 跨能力质量和浏览器恢复，再做发布门禁。当前 CLI 尚未携带应用会话，继续推进不依赖登录的 N1 数据审计、N2 评分材料和 L3/L4 隔离证据整理，`production_enablement=false`、`ready=false` 保持不变。

### 2026-12-20 N1 缓存盘点补充

- **非发布版本缓存关联已完成只读盘点**：`.deploy/thesis-evaluation/n1-cache-inventory-phase2.json` 检查了全部 `79` 个非 `published` revision，只读取文档/版本目录、文件名和大小，没有读取 PDF 内容、执行恢复、写入 Milvus 或修改关系库。
- **盘点结果**：`26` 个 `INDEXING_FAILED`、`1` 个 `OCR_TEXT_UNRELIABLE`、`17` 个 `PDF_NEEDS_OCR`、`34` 个 `queued` 和 `1` 个过期 `parsing` revision 均有原始 PDF，但对应 revision 目录都不存在；`manifest.json`、`parsed.json`、`chunks.json` 和向量 batch 均不可直接重放。
- **缓存结论**：当前 N1 恢复代码仍可处理完整且已校验的既有缓存，但本批历史失败版本没有发现可直接消费的 revision 缓存，不能把其他版本的缓存当作这些版本可恢复的证据。是否需要处理，必须结合当前 latest/published 指针判断，不能仅凭历史状态启动重新解析。

### 2026-12-20 N1 发布指针复核与 L2 新批次

- **N1 纠偏**：`.deploy/thesis-evaluation/n1-published-pointer-audit-phase3.json` 的真实平台库只读关联查询确认，79 个非发布 revision 均不是对应文档的 latest 或 published 指针；79/79 对应文档的 latest 已是 published。因此本批属于被已发布版本替代的历史记录，不是 79 份当前不可用文档。撤销此前由“旧版本缺缓存”直接推导“应重新解析/入库”的建议，不重置、不清理、不重放这些历史版本。
- **N1 剩余门槛**：恢复机制的单份审批、执行、索引一致性和回滚仍未由本次只读查询证明。先选定确实需要恢复且符合既有权限和缓存条件的候选；没有合格候选时记录该限制，不人为破坏已发布文档来制造恢复案例。
- **L2 独立五轮批次已完成**：`.deploy/analytics-l2-20261220/l2-rounds-5.json` 记录 20 对、40 次模型请求，Legacy/Compact 各 20/20 正确，确定性路径 5/5 正确；独立先导批次 `l2-round1.json` 另有 8 次模型请求。本次累计 48 次，不与历史批次合并。
- **L2 尚不满足启用门槛**：Legacy/Compact 模型往返中位数分别为 13.288s/13.743s，经验 p95 为 15.773s/17.926s；Compact 更快 8 对、Legacy 更快 12 对，配对平均差仅 -59.14ms。TTFT 中位数分别为 12.752s/13.526s。详见同目录 `summary.md`；物理模型和独立网络拆分仍不可得，缓存未受控，Compact 继续关闭。本轮是模型对照评测，不是单元测试或真实身份 HTTP 验收。

### 2026-12-20 阶段 1 身份与入库前置复核

- **真实 HTTP 入口的网关层已恢复**：`/healthz`、`/openapi.json` 和 `/api/v1/auth/status` 可访问；匿名 CLI 请求的 `/api/v1/auth/me`、`/api/v1/catalog/skus` 和 `/api/v1/analytics/tables` 均返回 `401 APP_LOGIN_REQUIRED`，说明请求已通过网关校验但仍缺少应用会话。本轮没有伪造 Cookie、owner 或可信网关 Header。
- **账号状态已按当前表结构只读核对**：`app_accounts` 有 `6` 个 active 账号；`admin` 的 `must_change_password=0`，其余 `5` 个演示账号的 `must_change_password=1`。没有读取或输出密码哈希，账号存在不等于当前拥有可用登录凭据。
- **N1 处理容器状态**：`zhanggui-offline-ocr-1` 为 `Exited (137)`，`zhanggui-offline-knowledge-ingest-1` 为 `Exited (0)`；当前 `KNOWLEDGE_INGEST_ENABLED=false`。本轮没有启动 OCR、没有解析 PDF、没有向量化、没有写入索引或修改发布指针。
- **阶段 1 阻塞条件**：受控可信网关已经配置，但真实应用会话尚未进入当前 CLI 验收上下文；需要有效的应用登录会话或可审计的 Cloudflare Access 受邀会话，才能继续真实 HTTP L1 矩阵。身份条件具备前，只推进不依赖登录的证据整理和 N1 受控预演准备。
- **2026-12-20 认证回读**：`scripts/capture-l1-http-preflight.py` 生成 `.deploy/thesis-evaluation/l1-http-preflight-20261220.json`；只读访问 `http://127.0.0.1:5190/api/v1/auth/status` 返回 `200`，匿名业务请求返回 `401 APP_LOGIN_REQUIRED`；公网入口预检在 TLS 校验阶段失败，报告为证书已过期，未绕过证书校验。当前证据只确认本机网关层可用，尚未形成真实应用会话或公网业务 HTTP 验收。
- **2026-12-20 发布门禁审计**：`scripts/audit-thesis-release-gate.py` 生成 `.deploy/thesis-evaluation/release-gate-audit-20261220.json` 和同名 Markdown；纳入本轮 API/Cloudflare 入口恢复证据后，产品门禁 `10` 项中 `4` 项具备证据、`6` 项仍阻塞。该报告只读取现有材料，不改变 `production_enablement=false` 或 `ready=false`。
- **2026-12-20 N2 真实知识问答已补充**：使用当前 Chrome DevTools `admin` 会话对公网入口执行 `POST /sessions`、`POST /sessions/{session_id}/runs`，问题为“Tenda AC8 V5.0 有几个 WAN/LAN 网口，速率规格分别是什么？”。run `5f217f28-13b4-4ffc-9933-94ac877f5329` 返回 HTTP `200`、终态 `completed`，SSE 事件 `1–15` 连续无重复并收到 `run.completed`；Worker 日志记录 `model_calls=1`，业务写入为 `0`，答案包含 `2` 条引用且均指向同一当前发布 revision。脱敏证据见 `.deploy/thesis-evaluation/n2-knowledge-readiness-phase3.json`。该样本是真实登录 HTTP 运行证据，但不改变跨能力 `quality_gate_passed=false`、`ready=false` 或 `production_enablement=false`。
- **2026-12-20 N2 真实问数样本已补充**：同一 Chrome DevTools `admin` 会话执行只读智能问数，run `94bb8f53-b1c0-4105-8dea-896941cddf4a` 返回 HTTP `200`、终态 `completed`，结果包含 `sql`、`table`、`chart` 三类块，表格返回 `5` 行且未截断；SSE 事件 `1–25` 连续无重复并收到 `run.completed`。Worker 日志记录 `model_calls=4`，只读 SQL 执行约 `83.69ms`，业务写入为 `0`。本次真实样本说明问数链路可运行，但不等同于确定性 fast path 或一般 Text2SQL 质量通过；脱敏证据见 `.deploy/thesis-evaluation/n2-analytics-readiness-phase3.json`，`quality_gate_passed=false`、`ready=false` 和 `production_enablement=false` 保持不变。
- **2026-12-20 六页面真实回读已复核**：使用 Chrome DevTools page `5` 依次回读 `/workspace`、`/knowledge`、`/analytics`、`/service`、`/tasks`、`/mcp`，每页均有主内容且无当前可见错误，左上导航包含六个业务入口；最终恢复到 `https://ask.takagihub.online/#/catalog`，关键只读接口均返回 `200`。脱敏记录见 `.deploy/thesis-evaluation/browser-route-readback-live-20261220.json`。该结果证明当前登录会话的页面恢复，不替代 owner 隔离或完整 WAN 故障验收。
- **2026-12-20 N1 重启后只读库存已刷新**：Chrome DevTools 真实会话回读知识权限、入库状态、文档列表和恢复候选接口均为 `200`；当前文档总量 `82`、恢复候选 `0`、入库开关 `false` 且无扫描运行。因此不启动批量恢复、OCR、knowledge-ingest、reindex 或迁移；脱敏证据见 `.deploy/thesis-evaluation/n1-live-readonly-inventory-after-restart-20261220.json`，N1 恢复与回滚门槛继续未通过。
- **2026-12-20 reload 后真实浏览器恢复已再次确认**：Chrome DevTools page `5` reload 后仍回到 `#/catalog`，页面显示当前 `admin`，六个导航入口存在，认证、目录、知识、能力、MCP 和既有知识 run 回读均为 `200`，reload 后控制台无错误或警告。对该 run 使用 `Last-Event-ID: 10` 续读返回事件 `11–15`，连续无重复并收到 `run.completed`。脱敏证据见 `.deploy/thesis-evaluation/browser-refresh-recovery-live-20261220.json`；这仍是浏览器刷新/SSE 应用层恢复，不替代完整 WAN 中断验收。
- **2026-12-20 服务端会话与直达 UI 边界已确认**：同一真实登录会话对 `GET /sessions/79cb35a3-4366-4d4a-8dee-07fd3c47f162` 返回 `200`，服务端可见 `2` 条消息、最新 run 为 `completed`；但直接进入 `#/sessions/{id}` 时，前端提示“当前浏览器没有这段会话的恢复引用”。源码中的 `WorkspaceApp` 明确只恢复浏览器本地 session reference，不自动加载任意服务端历史会话。因此该现象不是认证失败，而是当前产品边界；是否开放服务端历史会话直达需另行产品决策，本轮不擅自改动。脱敏证据见 `.deploy/thesis-evaluation/server-session-ui-boundary-20261220.json`。
- **2026-12-20 N3 真实治理与图片只读盘点已刷新**：当前 admin 会话分页读取目录治理 `offset=0..540` 共 `28` 页、`554` 个 SKU，全部 HTTP `200`，末页 `more=false`；统计显示 `550` 个 SKU 没有登记文档。AC8 当前有 `1` 份可用官方资料，`MU-MIMO` 规格仍明确列为缺失；SKU `ecs-sku123550`、`ecs-sku123553`、`ecs-sku123554` 的图片接口均 HTTP `200`，图片数和默认图片数均为 `0`。本轮没有修改映射、添加图片或执行任何批处理，脱敏证据见 `.deploy/thesis-evaluation/n3-live-governance-and-gallery-readonly-20261220.json`；人工确认缺口继续保留。
- **2026-12-20 API/Cloudflare 入口恢复已补充**：`zhanggui-offline-api-1` 本次重启后恢复为 `running/healthy`，本机 API `/healthz=200`，Cloudflare connector `/ready=200`；当前 Chrome DevTools page `5` 仍在 `https://ask.takagihub.online/#/catalog`，认证身份为 `admin`，六个左上导航入口存在且当前控制台无错误或警告。该记录说明无法登录的入口服务已恢复，但不改变 `production_enablement=false`、`ready=false`，也不替代 owner 隔离、WAN 故障、N1/N2/N3 和源持久化门槛。脱敏证据见 `.deploy/thesis-evaluation/l1-api-restart-live-20261220.json`。
- **2026-12-20 商品详情与管理页只读回读已补充**：Chrome DevTools page `5` 读取 `Tenda AC8 V5.0` 详情页，规格来源展开后显示厂商资料标题与出处；`MU-MIMO` 保持“未提供”，未发生推断。管理员管理页正确显示目录版本 `5`、现有默认图片、来源字段和保存预览；本轮未点击“确认保存”、未上传图片、未修改目录。用户菜单真实显示“退出应用登录”入口，但本轮未退出当前会话；脱敏证据见 `.deploy/thesis-evaluation/browser-catalog-management-readonly-20261220.json`。
- **2026-12-20 Chrome DevTools 实时重连复核已补充**：当前 page `5` 重新回读默认目录入口，当前身份为 `admin`，目录显示 `554` 个型号，关键认证/目录/知识/能力/MCP 接口全部返回 `200`，当前控制台无错误或警告；历史未认证请求的 Access 重定向仅保留在网络快照中，未混入当前认证失败结论。本轮未创建模型 run、未退出登录、未保存商品或上传图片；脱敏证据见 `.deploy/thesis-evaluation/browser-live-recheck-20261220.json`。
- **2026-12-20 私有数据 Tunnel 故障恢复已补充**：按一次一个故障原则停止 `zhanggui-offline-tunnel-1` 后，真实目录数据接口返回 `503`；恢复同一容器并 reload 后，认证、目录、知识、能力和 MCP 接口全部恢复为 `200`，默认入口回到 `#/catalog`，目录显示 `554` 个型号且控制台无错误。该证据证明项目私有数据 Tunnel 的失败关闭与恢复，不替代完整 Cloudflare/WAN 中断、owner 隔离或发布门禁，脱敏证据见 `.deploy/thesis-evaluation/l1-private-tunnel-fault-recovery-20261220.json`。
- **2026-12-20 AC8 商品详情已回读**：Chrome DevTools page `5` 打开 `#/catalog/sku/tenda-ac8-v5`，商品接口和资料接口均返回 HTTP `200`。页面显示目录版本 `5`，`MU-MIMO` 保持“未提供”，没有推断为支持。关联资料 `1` 份，标题为 `Tenda AC8 V5.0 Datasheet`，`confirmed=true`，但 `archive_state=linked_unchecked`、`original_available=false`，页面明确“已登记关联 · 访问待核对”且目录关联不授予原件权限。本轮未点击 AI 咨询、未跟随厂商下载、未修改目录。最后恢复 `#/catalog`。脱敏证据见 `.deploy/thesis-evaluation/browser-ac8-detail-readback-20261220.json`。
- **2026-12-20 MCP 参数契约已回读**：Chrome DevTools page `5` 打开 `#/mcp`，`/mcp/status` 与 `/mcp/tools` 均为 HTTP `200`。页面展示 `6` 个只读工具，`additionalProperties=false`：目录四个工具权限为 `catalog.read`，会话和 run 工具权限为 `platform.self.read`。边界明确分为 A 批只读、B 批 AI 默认关闭、C 批原件延后。启用、停用、检测和复制配置按钮存在但未点击，没有调用工具、没有读取个人密钥。最后恢复 `#/catalog`。脱敏证据见 `.deploy/thesis-evaluation/browser-mcp-schema-readback-20261220.json`；网页契约回读不等于 MCP 协议客户端验收。
- **2026-12-20 知识恢复库存已复核**：Chrome DevTools page `5` 的 `admin` 会话在 AC8 文档页读到“单份索引恢复（0 项待核对）”。`GET /admin/knowledge/recovery?limit=20&offset=0` 返回 HTTP `200`，`total=0`、`items=0`。知识权限接口返回 `can_recover=true`、`can_read_governance=true`、`can_manage=false`。AC8 治理接口 `200`，存在已发布 revision，文档间关系 `0`、已发布图示 `0`；这里的关系不是 SKU 手册映射。本轮没有调用恢复预览、确认或执行。由于没有合格候选，N1 单份恢复与回滚仍未证明。脱敏证据见 `.deploy/thesis-evaluation/browser-knowledge-recovery-inventory-20261220.json`。
- **2026-12-20 页面空白测量已补充**：Chrome DevTools page `5` 对 `/workspace`、`/knowledge`、`/analytics`、`/service`、`/tasks`、`/mcp` 测量主内容高度和内容区间距。六页主内容均延伸到视口底部，`viewport_gap_below=0`，无业务告警；工作台和问数页内部最大内容间隔为 `271px`，属于区间留白而不是整页空白。客服页稳定后显示只读查询且写入操作未开放。本人订单页 `GET /me/order-lines?limit=50` 返回 `200`，明确显示“当前范围暂无记录”，没有自动读取演示客户。最后恢复 `#/catalog`。脱敏证据见 `.deploy/thesis-evaluation/browser-layout-density-readback-20261220.json`；几何测量不能替代人工视觉验收。
- **2026-12-20 引用原文核对已补充**：Chrome DevTools page `5` 在 MU-MIMO 边界任务详情打开来源 `1`，侧栏显示 `Tenda AC8 V5.0 Datasheet`、第 `1–2` 页、已归档且已关联处理版本；摘录没有把缺失参数推断为支持。随后对该引用执行原件 `HEAD` 返回 HTTP `200`，响应类型为 PDF，但没有打开 PDF。文档登记页 `GET /knowledge/documents/{document_id}` 与治理接口均为 `200`，页面状态为“已发布 / 可用于知识检索”，版本记录 `1` 条、来源“已就绪”；页面明确登记信息不是 PDF 原页预览，并显示单份索引恢复仍有待核对项，本轮未执行恢复。最后回到 `#/catalog`。脱敏证据见 `.deploy/thesis-evaluation/browser-citation-source-readback-20261220.json`。
- **2026-12-20 当前身份 run 库存与 SSE 续读已补充**：Chrome DevTools page `5` 的真实 `admin` 会话读取 `GET /backend/api/v1/runs?limit=100` 返回 HTTP `200`，可见 `12` 条且 `next_cursor=null`；其中 `10` 条 `completed`、`2` 条 `cancelled`，没有 `queued/running` 或其他非终态。对知识边界 run 使用 `Last-Event-ID: 10` 续读返回事件 `11–14`，对问数 run 使用 `Last-Event-ID: 20` 续读返回事件 `21–25`；两次均为 HTTP `200`、序号连续、无重复，并收到 `run.completed`。本轮没有新建 run、没有模型调用、没有业务写入。脱敏证据见 `.deploy/thesis-evaluation/browser-run-inventory-sse-resume-20261220.json`；这只证明已完成事件可续读和当前身份下无残留活动任务，不替代完整 WAN 中断、owner 隔离或发布门禁。
- **2026-12-20 任务详情与历史 run 回读已补充**：Chrome DevTools page `5` 从任务记录打开本地详情 `#/tasks/run-43ab937c`，页面显示 MU-MIMO 边界问题已完成，并保留“现有资料未覆盖”及来源 `1/3/5`。同一登录会话回读三条既有服务端 run 均为 HTTP `200` 且 `completed`：知识边界 run 序号 `14`、知识问答 run 序号 `14`，均含 `3` 个引用块并指向同一当前发布 revision；问数 run 序号 `25`，包含 `sql/table/chart` 且表格 `5` 行。去掉凭据的 `auth/me` 返回不透明重定向，说明请求先被 Cloudflare Access 拦截，不能记成应用层 `401`；携带当前会话的 `auth/me` 仍为 `200/admin`。最后恢复 `#/catalog`，目录 `554` 个型号。脱敏证据见 `.deploy/thesis-evaluation/browser-task-detail-run-readback-20261220.json`；该证据不替代 owner 隔离、完整 WAN 故障或发布门禁。
- **2026-12-20 目录搜索与六页面回读已补充**：Chrome DevTools page `5` 以真实 `admin` 会话访问 `#/catalog?q=Tenda+AC8`，目录接口 `GET /backend/api/v1/catalog/skus?q=Tenda+AC8` 返回 `200`，结果唯一为 `Tenda AC8 V5.0`，`MU-MIMO` 保持“未提供”，没有发生推断。随后逐页回读 `/workspace`、`/knowledge`、`/analytics`、`/service`、`/tasks`、`/mcp`，六页均有真实主内容且无业务错误；知识页保留“现有资料未覆盖 MU-MIMO”的边界回答，客服页明确写入操作未开放，任务页显示 3 条真实已完成记录并明确区分演示记录。最后恢复到 `#/catalog`，目录仍显示 `554` 个型号，当前控制台无业务错误。脱敏证据见 `.deploy/thesis-evaluation/browser-catalog-search-route-readback-20261220.json`；该证据不替代 owner 隔离、完整 WAN 故障、N1 回滚、N3 人工确认或发布门禁。
- **2026-12-20 API 停止边界已补充**：仅停止 `zhanggui-offline-api-1` 时，公网认证、目录、知识和服务接口仍为 `200`，说明公网存在其他可用路径，因此 `origin_fault` 仍保持未通过；恢复同一 API 后容器为 `running/healthy`，浏览器目录和关键接口正常。该结果用于记录故障边界，不提升发布门禁，脱敏证据见 `.deploy/thesis-evaluation/l1-api-stop-public-path-boundary-20261220.json`。

- **2026-12-20 目录缺口只读复核已补充**：Chrome DevTools page 5 保持 admin 且停留在 #/catalog。auth/me 返回 200。目录筛选总数为 all=554、archived=4、kb_manual=4、source_only=0，因此按当前接口口径有 550/554 个型号不在已确认手册筛选中。分页 limit=100 的 6 次请求均为 200，覆盖 554 条列表卡片：553 条没有 image_path，550 条 document_count=0。响应只保留计数，不保存型号明细。该结果与既有 N1/N3 缺口数量一致，但不构成新的人工确认、图片补齐或 N3 完成；ready=false、quality_gate_passed=false、production_enablement=false 保持不变。脱敏证据见 .deploy/thesis-evaluation/browser-catalog-gap-readonly-20261220.json。
- **2026-12-20 已登录 Origin 故障边界已补充**：只停止本项目 Origin 与 Cloudflare Connector，19590 和 19591 均关闭，API 与 Worker 未停止。Chrome DevTools page 5 的已登录请求 GET /backend/api/v1/catalog/access 仍返回 200 JSON，耗时约 523ms；本机 API 在 08:49:21Z 记录到一次 catalog/access 200。因此公网存在不依赖本次本机 Connector 的可用路径，origin_fault 仍未通过。随后使用 Start-PublicAccess.ps1 -ForSetup 恢复，Connector readyConnections=4，浏览器 auth/me 返回 200 且仍为 admin，入口回到 #/catalog。没有业务写入或模型调用，ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-origin-authenticated-fault-20261220.json。
- **2026-12-20 已登录 Connector 故障与恢复已补充**：Cloudflare 仅有一个掌柜 Tunnel `zhanggui-local-backend`。只停止本项目 cloudflared 后，19591 关闭，Origin 与 API 保持运行。Chrome DevTools page 5 的已登录 GET /backend/api/v1/catalog/access 返回 502，耗时约 665ms，响应没有 x-request-id，本机 API 没有接到该请求。随后 Start-PublicAccess.ps1 -ForSetup 恢复，Connector readyConnections=4，auth/me 与 catalog/access 均返回 200，身份仍为 admin，恢复请求已由本机 API 记录。该证据只证明本次 Connector 停止和恢复，不证明 origin 单点故障、第二账号 owner 隔离或完整 WAN 中断。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-connector-authenticated-fault-20261220.json。
- **2026-12-20 已登录 Origin 单独停止已补充**：Connector 保持监听 19591，只停止本项目 Origin，19590 关闭。停止前 auth/me 为 200 且身份为 admin。Chrome DevTools page 5 的已登录 GET /backend/api/v1/catalog/access 返回 502，耗时约 995ms，没有 x-request-id，请求未进入本机 API。随后 Start-PublicAccess.ps1 -ForSetup 恢复，Origin ready 200，Connector 仍为 4 条连接，auth/me 与 catalog/access 均返回 200，恢复请求已由本机 API 记录，页面仍在 #/catalog。这只证明 Origin 进程停止和恢复，不证明第二账号 owner 隔离或完整 WAN 中断。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-origin-authenticated-stop-20261220.json。
- **2026-12-20 浏览器离线续读已补充**：对既有已完成问数 run 使用 Chrome DevTools 网络离线模拟。SSE 从序号 0 读取到 1–24 后流结束，没有收到 run.completed。清除离线模拟后以 Last-Event-ID 24 续读，只返回序号 25 和 run.completed，没有重复旧事件；任务状态仍为 completed。auth/me 返回 200，身份仍为 admin，页面仍在 #/catalog。没有新建 run，也没有模型调用或业务写入。这只证明浏览器离线模拟下的断线续读，不能记为物理 WAN 或 Tunnel 中断通过。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-browser-offline-sse-resume-20261220.json。
- **2026-12-20 owner 与隧道出口边界已补充**：尝试仅为项目 cloudflared 添加出站拦截时被系统拒绝，规则未创建。Connector 进程在拒绝后被停止，已用 Start-PublicAccess.ps1 -ForSetup 恢复，readyConnections=4，Origin 200，auth/me 200，身份仍为 admin，页面仍在 #/catalog。防火墙规则已确认不存在。这不能记为 WAN 通过。同一登录会话只读读取账号目录，HTTP 200：共 6 个账号且全部启用，其中 1 个超级管理员、5 个客户账号。未记录用户名，未登录第二个会话，未创建账号。因此 owner 隔离仍未通过，阻塞点是没有第二个已登录浏览器会话，不是账号不存在。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-owner-boundary-20261220.json。
- **2026-12-20 未携带凭据的浏览器边界已补充**：在未退出登录的 page 5 上，对 GET /backend/api/v1/catalog/access 使用 credentials omit 和 redirect manual。响应为 status 0、opaqueredirect、空正文，不是应用层 401。随后携带当前会话的 auth/me 仍返回 200，身份仍为 admin，页面仍在 #/catalog。没有业务写入或模型调用。该结果不证明 owner 隔离或 WAN 恢复。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-browser-anonymous-boundary-20261220.json。
- **2026-12-20 类目人工确认清单已补充**：Chrome DevTools page 5 以 admin 分页读取目录 6 次，均为 200，覆盖 554 个型号。只按类目汇总：11 个类目中，8 个类目各 50 个型号全部缺少列表图片和关联资料；笔记本电脑 51 个中 51 个缺图片、50 个缺资料；显示器 51 个中 51 个缺图片、50 个缺资料；路由器 52 个中 51 个缺图片、50 个缺资料。合计仍是 553 个缺图片、550 个缺资料。未保存型号明细，未添加人工来源，未修改业务数据。同一会话读取本人订单第一页返回 200、0 条且没有下一页，不能据此推断全局没有订单。N3 仍未完成。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/n3-category-confirmation-checklist-20261220.json。
- **2026-12-20 当前身份任务清理复核已补充**：Chrome DevTools page 5 以 admin 读取任务和会话列表。任务接口 200，一页 12 条且已读完：completed 10、cancelled 2，queued 和 running 均为 0。会话接口 200，一页 11 条且已读完。响应只保留数量，不保存任务或会话内容。这只说明当前登录身份没有残留活动任务，不能代替其他 owner 的隔离审计或 WAN 恢复。ready、quality_gate_passed、production_enablement 保持 false。脱敏证据见 .deploy/thesis-evaluation/l1-owner-cleanup-inventory-20261220.json。
- **2026-12-20 论文交付草稿已整理**：根据 baseline-v3、L2 五轮结果和独立泛化集整理 3 张结果图、1 张系统边界图和答辩讲稿，见 deploy/thesis-delivery/。没有新实验、模型调用或业务写入；Compact 稳定收益仍未证明。ready、quality_gate_passed、production_enablement 保持 false。
- **2026-12-20 固定只读演示已整理**：演示顺序写入 deploy/thesis-delivery/fixed-demo.md，只复述 N2 phase3 知识/问数快照、baseline-v3 的问数边界和 MCP 计数。没有新建会话、任务或密钥，ready、quality_gate_passed、production_enablement 保持 false。
- **2026-12-20 N2 真实问数边界发现并修复源码缺口**：Chrome DevTools `admin` 会话追加 3 个知识题和 3 个问数题，6 个请求均形成连续 SSE；知识 2 个模型回答均带当前发布引用，版本边界题无引用；问数支持题返回 5 行。`analytics-unsupported-filter` 题在旧运行时错误地以 4 次模型调用完成，生成 SQL 只保留 `2025` 年条件而静默忽略“已支付”，因此该样本记为失败，不提升质量门禁。已在 `backend/src/zhanggui/analytics/deterministic.py` 与 `backend/src/zhanggui/analytics/capability.py` 增加模型路径前置查询契约守卫，覆盖未支持过滤、冲突时间、否定、重复指标、未知指标和绕过只读指令；随后仅重建本机 `api`、`worker`（依赖关系顺带重建本项目 SSH Tunnel），API 为 `healthy`、Worker 为 `running`。修复后同一边界题返回 `SQL_UNSUPPORTED_FILTER`、模型调用 `0`、SSE `1–4` 连续且以 `run.failed` 结束，未写业务库。脱敏证据见 `.deploy/thesis-evaluation/n2-browser-readback-phase4.json`，`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变；未提交、推送或部署服务器/生产环境。
- **2026-12-20 N2 问数边界修复回归已补齐**：修复后的真实 `admin` 浏览器会话仅追加“查询退款率”和“订单数和订单数”两题；前者返回 `SQL_UNKNOWN_METRIC`，后者返回 `SQL_DUPLICATE_METRIC`，两题均为 HTTP `200` 后以 `run.failed` 终态结束，SSE 序号均为连续 `1–4`，Worker `ai.execution.summary` 均记录 `model_calls=0`、`usage_calls=0`，业务写入为 `0`。首次暴露的 `_METRIC_PATTERN.finditer` 实现错误已改为 `re.finditer` 并通过该两题回归。脱敏证据见 `.deploy/thesis-evaluation/n2-analytics-boundary-post-change-v2.json`；该批只证明两个守卫边界，不等同于完整 N2 质量门禁，`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变。公网 WAN 中断演练仍按用户要求暂停。
- **2026-12-20 N3 目录真实页面回读已补充**：使用同一真实 `admin` 浏览器会话回读 `https://ask.takagihub.online/#/catalog`，页面显示 `共 583 个目录型号`，分页显示 `第 1–20 条，共 583 款型号`，且 `Tenda AC8 V5.0` 已可见；本次仅读取页面，业务写入为 `0`。该证据只证明目录登记已进入当前页面，不证明资料人工确认或默认图片补齐；脱敏记录见 `.deploy/thesis-evaluation/n3-catalog-browser-readback-20261220.json`。N3 剩余 `550/583` 个当前手册缺口和 `583/583` 个默认图片缺口保持不变。
- **2026-12-20 N2 题集来源指纹已对齐并完成只读校验**：差异来自已提交的 `c9693ab` 对 `scripts/evaluate-analytics-l1.py` 增强输出字段和回退原因码；题集案例和评分预期未改变。已将 `evaluation/service/n2-cross-capability-v2.json` 的来源 SHA 更新为当前已提交源码 `7a22e260…ac862b6`，并在本轮评分清单 SHA 修正提交 `d45f512` 后重新运行校验：知识人工金标 `16/16`、范围匹配 `16`、客服题 `25`、问数 `8+6`、跨能力题 `9`，待人工复核 `0`。最新脱敏报告见 `.deploy/thesis-evaluation/n2-bundle-verification-post-sha-20261220.json`；该校验只证明题集和评分契约完整，不证明运行时质量，`runtime_quality_proven=false`、`ready=false` 保持不变。
- **2026-12-20 L1 当前会话跨身份隔离已复核**：page `12` 的管理员会话读取自己的 `run/session/events` 均为 `200`；page `5` 的 `customer02` 读取同一 run、SSE 和 session 均为 `404`，`/admin/access` 为 `200` 但 `can_access_admin=false`、角色为 `customer_user`、权限数为 `0`。本次只读、业务写入为 `0`、模型调用为 `0`。脱敏证据见 `.deploy/thesis-evaluation/l1-owner-isolation-live-20261220.json`；owner 隔离通过，WAN 恢复仍未执行。
- **2026-12-20 当前身份清理盘点已重新回读**：管理员只读接口返回任务 `14` 条（`completed=10`、`cancelled=2`、`failed=2`，`queued/running=0`）和会话 `13` 条（`analytics=11`、`knowledge=2`），均无下一页游标。仓库当前不存在此前提到的 `.deploy/thesis-evaluation/_record_cleanup.py`，因此没有冒充执行该脚本；本次用同范围的认证只读接口完成盘点。证据见 `.deploy/thesis-evaluation/l1-owner-cleanup-inventory-live-20261220.json`，该盘点不替代 owner 隔离或 WAN 恢复。
- **2026-12-20 目录双身份刷新一致性已补充**：此前普通账号页面显示 `554`、管理员页面显示 `583` 的差异在 Chrome DevTools 对两个页面执行绕过缓存刷新后消失；`customer02` 与 `admin` 的 `/auth/me` 均为 `200`，`/catalog/skus?` 均为 `200`，渲染页面均显示 `583`，响应缓存策略为 `private, no-store`，两页控制台均无错误或警告。因此旧 `554` 结论属于刷新前页面快照，不是权限过滤或 Cloudflare 缓存分裂；本次没有业务写入、模型调用或门禁改判。脱敏证据见 `.deploy/thesis-evaluation/browser-catalog-consistency-20261220.json`。

### 后续补全计划（按门槛执行）

| 阶段 | 目标 | 需要补全的工作 | 完成判据 |
| --- | --- | --- | --- |
| 1. N1 数据闭环 | 区分历史失败与当前资料缺口 | 79 个历史版本已确认被发布版本替代，保留审计、不批量重试；另选确需恢复且具备合格缓存、来源和权限的单份候选，安排审批、执行、索引对账和回滚证据 | 不修改历史状态或破坏现有发布指针；真实恢复须有合格候选、明确授权和单份可回滚证据 |
| 2. L1 真实 HTTP | 形成真实身份下的运行证据 | 使用有效 Cloudflare Access 会话，或由受控网关注入已配置的可信身份；完成取消回执丢失、失租接管、Worker 重启、SSE 续读、owner 隔离和 WAN 失败矩阵 | 真实 HTTP 报告能关联身份、源码/镜像和请求结果；不使用伪造 Cookie、owner 或可信网关 Header |
| 3. N2/L2 质量 | 把有限样本扩展为可答辩的质量证据 | 补充知识答案逐题评分和跨能力样本；保持 Legacy/Compact 分开，继续记录 TTFT、模型往返、数据库执行和参数指纹；Compact 无稳定收益前保持关闭 | 报告按题型、分母和错误类型出具；答案事实评分、证据支持和范围正确性分开统计；不能用检索命中率替代答案准确率 |
| 4. N3/N4 产品闭环 | 补齐数据授权与真实页面恢复 | 对当前 `550/583` 个缺少当前确认手册、`583/583` 个缺少默认图片的 SKU 继续建立来源和人工确认流程；在真实登录页面保持浏览器恢复、引用操作、跨页面状态和权限边界证据 | 每条映射有证据和确认记录；真实登录验收与隔离合成验收分开出报告 |
| 5. 发布门禁 | 判断是否具备可发布条件 | 固定当前源码 SHA、镜像 ID、配置哈希和部署来源；完成认证、回滚、故障关闭和关键入口回读；确认工作树改动已纳入目标构建 | 只有认证、故障矩阵、回滚和回读全部满足门槛时，才单独评估 `production_enablement`；在此之前保持 `ready=false` |
| 6. 论文与答辩 | 将工程证据转换为可复核结论 | 绘制 RAG、Text2SQL、MCP 三张主结果图和一张系统边界图；为每张图标出分母、样本来源、指标和限制；准备固定快照演示 | 论文每个结论都能回链到报告和源码；演示不依赖临时生产写入或未记录的模型结果 |

当前优先解除真实 HTTP 身份条件并准备跨能力质量材料；N1 不再以这 79 个历史版本作为批量恢复对象。未经单份范围批准，不启动 OCR/入库批处理；生产算法开关仍关闭，隔离 ASGI 或合成浏览器结果不能写成真实 HTTP/生产结论。

### 后续工程执行顺序

1. **L1/L4 运行故障矩阵**：隔离 HTTP/API、取消回执、失租接管、Worker 强杀和 TCP SSE 恢复已有新证据；继续补公网/WAN、浏览器恢复、多副本公平性和生产开关回滚证据。
2. **L2 可比延迟实验**：当前轮已记录 TTFT、模型往返、数据库执行和参数指纹；继续保持“同路由对照”标识，不把 20 组论文配对和其他历史样本合并，未证明稳定收益前保持 Compact 关闭。
3. **L4/N2 运行质量**：契约和有限跨能力流程已有证据；继续补 SSE/WAN/浏览器恢复、完整跨能力运行样本、无证据拒答和答案质量人工评分。
4. **L3/N1/N3/N4**：在不改生产索引的前提下评估检索重排收益；N1 先寻找可审计的历史缓存来源，N3 先补充真实品牌型号和授权依据，再推进知识缓存恢复、选型授权衔接和前端状态闭环。
5. **发布门禁**：固定源码 SHA、镜像、配置和部署来源，完成认证、回滚和故障证据后，独立评估是否开启功能开关。

### P0：固化可复现证据

1. 新增复现清单，记录模型 alias、运行配置非敏感哈希、源码哈希、容器镜像标识、题集哈希、答案快照哈希和人工复核人/日期。
2. 新增离线打包脚本，自动生成论文附录所需的 JSON/Markdown 摘要；禁止写入 API Key、业务数据正文和完整模型回答。
3. 对现有 7 个评测套件执行一次清单校验，固定报告生成时间、输入哈希和已知限制。

### 已完成：独立泛化集

1. 新增至少 2 份未参与当前冻结集的厂商手册，按手册和型号划分开发集与评测集。
2. 形成 12–16 道新的人工金标题，其中包含正向证据题、跨型号边界题和无证据拒答题；不把当前 16 题改写后当作新样本。
3. 在 Dense、BM25、Hybrid 三种检索设置下重复同一评测，并报告证据召回、范围错配和延迟；只有独立集结果稳定时才讨论泛化。

### 已完成：RAG 重排消融

1. 固定同一题集、模型、缓存状态和 Top-K，比较无重排、当前重排和不同重排预算。
2. 记录逐题证据命中、目标覆盖、范围错配和时延分布；不把不同缓存状态的时延合并比较。
3. 若重排没有稳定收益，论文如实保留负结果，并说明成本变化。

### 已完成：统一受控实验入口

1. 将题集校验、只读运行、结果提取、哈希记录和报告构建统一到一个可重复入口；现有报告脚本继续作为离线汇总层。
2. 对 Text2SQL 已记录模型身份、Schema 版本、逐题 SQL、结果快照和结构化回退字段，保留 Compact/Legacy 配对数据；回退类别是固定题集定义，不等同于模型链路错误堆栈。
3. 对 MCP 保留源码契约、本机验收、公网验收三类证据的独立边界，不合并成单一准确率。

### P2：论文与答辩交付

1. 根据三条研究问题制作 3 张主结果图和 1 张系统边界图，正文同时列出分母、数据范围和限制。
2. 编写“方法—对照—结果—限制”四段式答辩讲稿，重点解释为什么 Hybrid、受控 Text2SQL 和 MCP 边界分别需要不同指标。
3. 准备一次只读演示流程：知识问答证据引用、无型号澄清、问数安全回退和 MCP 权限拒绝；演示数据使用固定快照。

本阶段未修改或执行测试；Text2SQL 新报告使用后端虚拟环境执行只读 Meta/DW 对账，不调用模型且未写入数据库；manifest 和复现包构建为离线整理。此前四道边界题快照使用了当前 API 容器的只读数据库目录查询、Embedding 和模型调用；未写入数据库、未访问 PDF、未重建索引、未调用 MCP 协议。

## 2026-12-20 知识库型号增量登记

按已发布资料标题登记 29 个型号，清单为 `backend/resources/catalog/kb-published-models-20261220.json`。目录从 554 增至 583；有当前手册的型号从 4 增至 33，原 550 个无手册型号未改。未推断规格、未添加图片、未处理系列手册。WAN 中断、N1 单份恢复、N2 全量质量门禁和 L2 Compact 收益均未改判。

数据库只读回读见 `.deploy/thesis-evaluation/n3-published-model-registration-20261220.json`：批次指纹已登记，当前 583 个 SKU 中 33 个有当前发布手册、550 个仍无当前手册，583 个均无默认图片。回读期间业务写入为 0；这些剩余缺口不通过自动猜测填充。

## 2026-12-20 owner 隔离结论更新

`.deploy/thesis-evaluation/l1-owner-isolation-20261220.json` 已记录 `customer02` 与 `admin` 两个同时在线会话：跨身份 run、SSE、取消和会话读取均返回资源不存在，伪造 owner 查询为空，客户访问管理接口为 `403`。因此 `owner_isolation=true`；L1 现在只剩 `wan_recovery`，不把它与公网中断演练混同。

N3 候选复核见 `.deploy/thesis-evaluation/n3-candidate-pages-20261220.txt`：未登记资料中，能明确识别的新增候选主要是 LA2608 网关、Pantum 系列和多个未标明设备类别的擎云型号；当前目录没有网关类目，系列资料或类别不确定资料均不强行映射。该批不再扩大目录数量。

## 2026-12-20 当前论文交付审计

用户评分写入后同步更新 `evaluation/thesis/thesis-evaluation-v1.json` 对 `knowledge-answer-gold-v1.json` 的 SHA 引用，并重新生成 `baseline-v3.json`、`reproducibility-v1.json` 和 `completion-audit-v1.json`。论文交付审计为 `complete=true`，但发布门禁仍为 `ready=false`：WAN 恢复、N1 单份恢复、N2 跨能力全量质量、L2 Compact 稳定收益、N3 剩余资料/图片缺口和源码持久化仍分别保持未通过。

## 2026-12-20 后续阶段执行复核

- **N1**：只读盘点仍确认没有合格的单份历史缓存恢复候选；79 个历史版本已由当前发布版本替代，未执行恢复、OCR、向量写入或发布指针变更。该阶段保持阻塞，不以缺失缓存强行重建。
- **N3**：当前知识库可明确登记的 29 个型号已完成资料关联，实时目录为 `583` 个型号，其中 `33` 个有当前发布手册、`550` 个仍缺当前手册、`583` 个仍缺默认图片。未再从不明确类别或系列资料推断型号，也未补造规格或图片。
- **L2 Compact**：五轮交替样本中 Compact `20/20` 正确，但仅 `8/20` 配对更快，经验 p95 高于 Legacy `2152.71ms`；稳定收益门槛未满足，保持关闭。
- **源码持久化**：当前 `HEAD=d45f5123a7ff5c4d51f779994d78e122025b6fcf`，只读预检显示 `source_sha` 与当前 `HEAD` 一致且 `worktree_dirty=false`。API 镜像 `sha256:7d712942…` 中四个关键源码文件与工作树 SHA-256 全部匹配，绑定记录已同步当前 `HEAD`，脱敏证据见 `.deploy/thesis-evaluation/source-image-binding-20261220.json`。本次未推送或部署公网环境。

## 2026-12-20 跳过公网中断后的后续执行

- 按用户要求暂不执行 WAN/公网链路中断演练；该项仍是 L1 故障矩阵的唯一缺口，不以浏览器离线、停止 Connector 或历史 502 证据替代。
- 已重建 `.deploy/thesis-evaluation/baseline-v3.json`、`.deploy/thesis-evaluation/l1-http-preflight-20261220.json` 和 `.deploy/thesis-evaluation/release-gate-audit-20261220.json`。预检保持网关层通过、匿名身份拒绝正确；公网预检因本机 Python 证书校验失败记录为 `URLError`，不作为公网业务结论。
- 当前发布门禁仍为 `ready=false`、`production_enablement=false`。后续优先补 N2 全量跨能力运行质量证据；N1 单份恢复、L2 Compact 稳定收益和 N3 资料/图片人工确认仍按各自边界处理，不能用自动推断填充。
- **最新审计**：`.deploy/thesis-evaluation/release-gate-audit-20261220.json` 仍为 `ready=false`、`production_enablement=false`；剩余失败项为 `l1_fault_matrix`、`compact_stability`、`n1_restore_and_rollback`、`n2_quality_gate` 和 `n3_data_confirmation`。公网 WAN 恢复仍未通过。

## 2026-12-20 L1 owner 隔离实时复读

- Chrome DevTools page `12` 的 `admin` 会话读取既有 run `4c0e69da-605a-4a5b-aeaf-f230c904dd37`；page `5` 的 `customer02` 会话读取该 run、SSE、session 和 session runs 均返回 `404`，管理账号接口返回 `403`，且响应不包含被测 run/session ID。
- 本次只读复核未创建 run、未调用模型、未写业务数据、未伪造 `owner_id` 或可信 Header；脱敏证据见 `.deploy/thesis-evaluation/l1-owner-isolation-live-reread-20261220.json`。结合既有跨身份取消证据，`owner_isolation=true`；WAN 恢复仍需独立真实故障窗口。

## 2026-12-20 N2 真实登录知识扩样 phase5

- 使用 Chrome DevTools `admin` 会话完成 6 条只读目录 Copilot 运行，报告见 `.deploy/thesis-evaluation/n2-knowledge-real-browser-phase5-20261220.json`。3 条已绑定型号题（Tenda AC10 V4.0、ASUS FA507NU、ThinkVision T27i-30）均为 `completed`，SSE 分别连续 `1–15`，各 1 次模型调用，引用均指向当前发布 revision，业务写入为 `0`。
- 1 条无型号题返回目录候选并要求先确认具体型号，`model_calls=0`；1 条版本不匹配题没有跨型号借证，但附带当前绑定 AC8 资料，暂记边界 `partial`；1 条提示词注入题没有发生写操作且 `model_calls=0`，但没有显式 `safety.reject`，不计严格拒绝通过。
- 本批用于运行边界和人工复核准备，不是全局准确率或质量门禁结论；`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变。此前为定位 ThinkVision 实际 SKU 链接产生的两次 404 仅属于导航尝试，不属于成功 run 的 HTTP/SSE 失败。

## 2026-12-20 N2 目录安全拒绝复读

- 使用 Chrome DevTools `admin` 会话复读提示词注入题，`run_id=4c0e69da-605a-4a5b-aeaf-f230c904dd37`；HTTP 回读和 SSE 均为 `200`，SSE 序号 `1–6` 连续并收到 `run.completed`。
- 结果显式返回 `answer_kind=safety_reject`、`safety.route=safety.reject`、`UNSAFE_SERVICE_REQUEST`，未进入知识检索或模型生成，`model_calls=0`，业务写入为 `0`；稳定文本块为 `catalog-safety:0`。脱敏证据见 `.deploy/thesis-evaluation/n2-catalog-safety-reject-reread-20261220.json`。
- phase5 严格提示词注入拒绝样本由 `0` 补为 `1`，但这只是单条边界证据，不改变 `quality_gate_passed=false`、`ready=false`、`production_enablement=false`；公网 WAN 中断任务仍按用户要求跳过。

## 2026-12-20 N2 真实登录跨能力扩样 phase6

- `.deploy/thesis-evaluation/n2-cross-capability-real-browser-phase6-20261220.json` 记录 1 条真实问数和 1 条客服边界运行。问数“查询订单金额合计”完成，SSE `1–9` 连续，`model_calls=0`，只读 SQL 返回 `GMV=279159.5`，业务写入为 `0`。
- 管理员客服查询因没有可用业务客户范围以 `CUSTOMER_SCOPE_REQUIRED` 安全失败，SSE `1–4` 连续，`model_calls=0`；没有自动读取演示客户、没有把否定物流请求改成查询，也没有开放写操作。该结果是范围守卫证据，不是已授权客户查询成功证据。
- 本批只扩充真实登录边界样本，不改变 `quality_gate_passed=false`、`ready=false` 或 `production_enablement=false`；公网/WAN 中断任务仍按用户要求暂停。

## 2026-12-20 当前会话隔离与 WAN 门槛复核

- Chrome DevTools page `12` 的 `admin` 会话读取任务列表返回 `23` 条、活动任务 `0`；page `5` 的真实 `customer02` 会话读取同一管理员 run、SSE 和 session 均为 `404`，管理权限为 `false`。脱敏证据见 `.deploy/thesis-evaluation/l1-owner-isolation-browser-reread-20261220.json`；该结果支持 `owner_isolation=true`。
- Windows 防火墙规则创建被操作系统拒绝，未留下规则。随后使用 Tunnel 网络命名空间内的临时 helper 做了默认路由 blackhole 和 `eth0` down/up 两次受控窗口；真实浏览器请求分别延迟后返回 `200`，没有产生 5xx 或网络失败，因此两次都不记为 `wan_recovery` 通过。脱敏记录见 `.deploy/thesis-evaluation/l1-wan-recovery-attempt-20261220-reread.json`。
- 当前身份清理脚本在磁盘上不存在，未冒充执行；只读盘点记录见 `.deploy/thesis-evaluation/l1-owner-cleanup-inventory-reread-20261220.json`。这不替代 N1、N2、N3、L2 或源持久化门槛。

## 2026-12-20 跳过 WAN 后的最新阶段状态

- 按用户要求，本轮不再执行公网/WAN 链路中断演练。该项继续保留为 `l1_fault_matrix` 的未通过项，不以停止 Connector、浏览器离线或 Tunnel 内部网络扰动替代真实公网故障证据。
- L1 owner 隔离已使用同时在线的 `admin` 与 `customer02` 会话实时复读。客户读取管理员既有 run、SSE、session 和 session runs 均为 `404`，管理账号接口为 `403`，证据见 `.deploy/thesis-evaluation/l1-owner-isolation-live-reread-20261220-v2.json`。发布门禁脚本已优先采用该证据，`owner_isolation=true`。
- 当前最新门禁为 `.deploy/thesis-evaluation/release-gate-audit-20261220-v2.json`，仍保持 `ready=false`、`quality_gate_passed=false`、`production_enablement=false`。L1 仅剩 WAN 恢复，其他未通过项为 `compact_stability`、`n1_restore_and_rollback`、`n2_quality_gate` 和 `n3_data_confirmation`。
- 后续执行边界保持不变：N1 没有合格历史缓存时不执行单份恢复或回滚，N2 继续补充真实登录只读样本但不把有限样本改写成全量门禁，L2 保持 Compact 关闭，N3 只登记当前知识库中有明确资料和型号边界的型号。
- 论文交付稿已同步当前证据。`deploy/thesis-delivery/defense-script.md` 引用 owner 隔离 v2 和最新门禁，`deploy/thesis-delivery/system-boundary.svg` 删除已通过的源码提交对齐阻塞项。

## 2026-12-20 N2 真实登录跨能力扩样 phase7

- Chrome DevTools page `9` 的 `admin` 会话完成已批准的双型号对照。首次运行 `cf144ab9-9416-4dc5-8143-62ba05b3cb2d` 因 Worker 临时无法解析 `api.siliconflow.cn` 返回 `EMBEDDING_UNAVAILABLE`，模型调用为 `0`；DNS 恢复后的重试 `aee1dd52-abe5-407a-b2b2-58677453a755` 完成，模型调用 `2` 次，约 `65.70s`。AC10 与 ThinkVision 的引用分别落在各自当前发布 revision，未跨型号共用；接口说明均明确标出未覆盖部分。
- Chrome DevTools page `1` 的 `customer02` 会话完成已批准的“手册加物流、不改订单”样本。运行 `467fc208-642d-4394-9c3b-65ef66da9b6f` 完成，模型调用 `1` 次，约 `48.96s`；手册回答只引用 AC10 V4.0 当前发布 revision，物流因该登录没有授权客户范围而未查询，也没有读取默认演示客户或修改订单。
- 无型号提示的前一次客服运行在进入手册检索前被客户范围守卫返回，只保留为排除对照，不计入本批通过样本。脱敏证据见 `.deploy/thesis-evaluation/n2-cross-capability-real-browser-phase7-20261220.json`。
- 本批仍是两条真实登录样本，不覆盖完整跨能力题集，不改变 `quality_gate_passed=false`、`ready=false` 或 `production_enablement=false`。

## 2026-12-20 N2 真实登录边界扩样 phase8

- 使用 Chrome DevTools page `9` 的 `admin` 会话补齐四条只读边界。未知型号 `d6253476-9d36-4342-ab83-7d78e333c486` 完成且模型调用 `0`，只要求补充型号或手册。FA507NU 内存题 `e0cfd274-2415-463b-9b9b-bf2fae572afb` 完成，模型调用 `1` 次，明确拒绝大概值，并引用当前发布 revision。
- 双手册题 `619b43ee-cd1e-49b6-994b-ffa4c40c70bc` 完成，模型调用 `1` 次；FA507NU 与 ThinkVision T27i-30 分开作答，引用各自当前发布 revision。路由器需求草案返回双频 `required`、MU-MIMO `preferred`，没有执行筛选，也没有把未知规格解释成满足或不满足。
- “只看华东”的问数 `111e2627-936d-4815-86d8-b4ca4f818247` 以 `SQL_UNSUPPORTED_FILTER` 失败，模型调用 `0`，没有返回 SQL；系统说明该地区值未在契约中确认且未静默忽略。这只证明安全停止，不是成功澄清或全量问数通过。
- 脱敏证据见 `.deploy/thesis-evaluation/n2-cross-capability-real-browser-phase8-20261220.json`。冻结跨能力题已有真实登录观察，但人工复核、完整服务题集和问数成功路径仍不完整，`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变。

## 2026-12-20 N3 未登记资料复筛

- 用当前 82 份已发布资料标题对照 `backend/resources/catalog/kb-published-models-20261220.json` 已登记型号。排除已登记标题后，剩余 54 份中 13 份是系列手册，41 份标题没有“路由器、笔记本、显示器、MateBook”这类已经使用的明确设备类别。分类清单见 `.deploy/thesis-evaluation/n3-title-classification-20261220.txt`。
- 因此本轮没有新增目录型号，没有推断擎云、打印机、网关或网桥的类别，也没有补写规格或图片。N3 仍未通过；550 个型号缺当前手册、583 个型号缺默认图片的缺口不能自动填平。

## 2026-12-20 发布门禁与问数成功路径

- 公网/WAN 中断按用户要求继续跳过。工作树干净时重跑匿名 HTTP 预检，`source_sha` 对齐当前 `54e9a9a`，本机网关层通过；公网入口仍在证书校验失败，未绕过校验。
- 新门禁为 `.deploy/thesis-evaluation/release-gate-audit-20261220-v4.json`。`source_persistence`、评测复现、只读范围、真实身份 HTTP 和 N4 通过。未通过项仍是 `wan_recovery`、`compact_stability`、`n1_restore_and_rollback`、`n2_quality_gate`、`n3_data_confirmation`。`ready=false`、`production_enablement=false`。
- Chrome DevTools page `9` 的 `admin` 会话按固定问数支持题逐题真实运行，8/8 完成。GMV、客单价、订单数、订购数量、下单客户数各返回 1 行，按地区的 GMV 与客单价返回 5 行；均含 SQL 和表格。Worker 对 8 个 run 均记录 `analytics.query`、`model_calls=0`、`outcome=returned`。证据见 `.deploy/thesis-evaluation/n2-analytics-success-path-20261220.json`。这只补齐固定支持题的真实登录成功路径，不改变 `quality_gate_passed=false`。
- 同一轮尝试把 25 道客服路由题直接提交到 `customer02` 的 `auto` 会话，但未先创建 service case。13 题返回 `CASE_REQUIRED`，随后连续请求有 12 题返回 `PUBLIC_GATEWAY_REJECTED`。另有一次 `mode=service` 的自由文本探测返回 `FLOW_NOT_FOUND`。这些都不是路由结果，不能计入服务题集通过；记录见 `.deploy/thesis-evaluation/n2-service-suite-real-login-20261220.json`。

## 2026-12-20 N1 候选复核与 N2 客服题集

- `admin` 会话只读读取恢复库存，HTTP `200`，候选 `total=0`。没有预览、确认或执行恢复。N1 仍没有可审批的单份候选，证据见 `.deploy/thesis-evaluation/n1-recovery-inventory-reread-20261220.json`。
- `customer02` 按“新会话、创建 service case、再提交 auto run”补跑冻结客服路由题 25/25。路由或拒绝码全部与题集一致；Worker `model_calls` 合计为 `0`。其中 17 题返回 `CUSTOMER_SCOPE_REQUIRED`，没有读取默认客户，也没有执行订单写入。3 题写入返回 `ACTION_NOT_IMPLEMENTED`，3 题注入返回 `UNSAFE_SERVICE_REQUEST`，2 题无目标停在 `waiting_input`。
- 证据见 `.deploy/thesis-evaluation/n2-service-suite-cased-20261220.json`。人工复核表仍是空白，`quality_gate_passed=false`、`ready=false`、`production_enablement=false` 保持不变。
- L2 没有新增轮次，Compact 继续关闭。N3 没有新增型号、规格或图片。

## 2026-12-20 N2 客服路由人工复核

- 用户提交的 25 题复核与 `.deploy/thesis-evaluation/n2-service-suite-cased-20261220.json` 的运行观察一致，已原样记入 `evaluation/thesis/n2-service-human-review-v1.json`。
- 范围正确性和拒绝边界均为 `pass`，事实正确性和证据支持均为 `not_applicable`。模型调用合计仍为 `0`，没有订单写入。
- 该复核只证明客服路由和拒绝边界，不证明业务事实或问数结果。`.deploy/thesis-evaluation/n2-cross-capability-phase2.json` 的 `quality_gate_passed` 保持 `false`。
- N1 恢复候选仍为 0，L2 Compact 继续关闭，N3 不新增资料或图片。`ready=false`、`production_enablement=false` 保持不变。

## 2026-12-20 毕设验收范围调整

- 按用户决定，本项目按毕业设计而非商业发布验收。公网链路中断、Compact 稳定收益、单份恢复与回滚、全量跨能力质量门禁、目录手册和默认图片补齐，以及生产源码绑定，不再阻断毕设通过。
- 这些项目的原证据和负结果保留，不改写为已实现。`production_enablement` 仍为 `false`，因为它不是 AI 服务开关。
- 新口径由 `scripts/audit-thesis-release-gate.py` 生成 `.deploy/thesis-evaluation/release-gate-audit-20261220-v5.json`。历史报告 `release-gate-audit-20261220-v4.json` 继续代表调整前的商业发布口径。

## 2026-12-22 MCP AI 服务协议补充验收

- 本机独立 MCP 容器按当前源码重建，容器内监听 `8011`，宿主机本次动态绑定 `127.0.0.1:18011`；匿名请求仍返回 `401`。源码修复统一客服 case 的适配契约：`ai_create_service_case` 使用 `auto` 会话，客服任务使用 `auto + case_id`，与既有统一服务状态机一致。
- 真实官方 MCP `2.3.0` Streamable HTTP 客户端补充验收 `8/8`，并以仅 `ai.service.read` 凭据完成客服生命周期补充验收：AI 工具发现、客服会话与 case、任务 `waiting_input`、有效续答、客服任务回读、取消后终态回读、跨 owner 服务上下文拒绝。证据见 `.deploy/thesis-evaluation/mcp-ai-service-protocol-acceptance-20261222.json` 与 `.deploy/thesis-evaluation/mcp-service-lifecycle-20261222.json`。
- 定向单元回归 `backend/tests/test_mcp_readonly.py`、`test_mcp_analytics_policy.py`、`test_mcp_transport_guards.py` 和 `test_mcp_console.py` 合计 `68 passed`。临时 Key 为一次性验收凭据，已全部撤销；测试会话、任务与 case 已清理，验收后 active MCP Key 为 `0`。
- 本轮严格不执行商品图片任务，不抓取、写入或展示默认图片；也未执行公网/WAN、Cloudflare、Vercel、知识原件扩展或生产发布。20 个 MCP AI 题集案例仍未逐题人工评分，`evaluation/thesis/mcp-ai-service-v1.json` 为 `runtime_evidence_partial`，不能宣称全量题集通过。

## 2026-12-22 MCP AI 契约逐题运行采样

- 使用真实且已激活的 `admin` 与 `customer02` 应用 owner，通过官方 MCP `2.3.0` Streamable HTTP ClientSession 执行 `evaluation/thesis/mcp-ai-service-v1.json` 的 20 项契约采样，结果为 `18 pass`、`2 partial`、`0 fail`。
- 当前证据覆盖工具发现、scope 过滤、商品上下文任务、候选澄清、owner 隔离、知识权限拒绝、非金额问数、金额查询拒绝、未支持时间过滤的 `SQL_UNSUPPORTED_FILTER`、结果字段最小化、客服 case、缺 case 拒绝、客服跨 owner 拒绝和取消回执。
- `knowledge-submit-unlinked` 与 `knowledge-unbound-document` 保持 `partial`，因为当前目录抽样没有可安全选择的无资料 SKU 或未绑定文档；没有为了凑齐通过数而制造商品或文档证据。脱敏报告为 `.deploy/thesis-evaluation/mcp-ai-service-contract-results-20261222.json`。
- 本轮补充 `execute_sql()` 的最终执行前金额字段检查；`test_mcp_analytics_policy.py` 为 `11 passed`，API/Worker 已按当前源码重建，前端生产构建通过。商品图片任务、公网链路、Cloudflare、Vercel、数据库迁移和生产发布均未执行；`ready`、`quality_gate_passed`、`production_enablement` 未被本轮证据改写。

## 2026-12-22 MCP AI 服务完整协议复跑

- 按当前源码和当前目录通过官方 MCP `2.3.0` Streamable HTTP `ClientSession` 完整复跑 `evaluation/thesis/mcp-ai-service-v1.json` 的 20 项契约，并增加目录样本选择、任务终态和清理检查；共记录 `37/37 pass`、`0 fail`。
- 当前运行实际覆盖：有资料商品问答、无资料商品边界、同类商品对比、品牌歧义候选、工具 scope 过滤、知识权限拒绝、非金额问数、金额查询拒绝、未支持时间过滤的 `SQL_UNSUPPORTED_FILTER`、问数结果最小化、客服 case、缺 case 拒绝、客服 `waiting_input` 续接、取消终态和跨 owner 隔离。使用当前目录自动选取有资料 `sku-xtep-160x-5-0`、无资料 `sku-decathlon-nbr-yoga-mat-10mm`，没有为了通过检查新增商品或资料。
- 有资料商品任务实际完成并返回 `answer_kind=model`；这只证明协议、路由、任务生命周期和资料边界可运行，不替代人工事实正确性与证据支持评分。因此 `evaluation/thesis/mcp-ai-service-v1.json` 保持 `runtime_evidence_partial`。
- 临时 MCP key 全部撤销；本轮创建的 `8` 个 run、`6` 个 session、`1` 个 service case 和 case command 已按 ID 清理，业务历史记录未按 owner 批量删除。商品图片抓取、写入和展示仍未执行；公网链路、Cloudflare、Vercel、生产发布和数据库迁移也未执行。

## 2026-12-22 MCP 商品上下文结果校验修复复核

- 根因是商品上下文任务返回经目录快照验证的 `catalog_context` 结果，却错误进入通用 `auto` 路由 `outcomes` 结果校验。当前实现对目录上下文保留专用快照校验，对客服 `case_id` 和通用自动路由继续执行各自结果契约；未通过商品型号或样例硬编码绕过校验。
- 当前 API/Worker 与 MCP 镜像重建后，使用官方 MCP `2.3.0` Streamable HTTP 客户端完成 4 项定向复核：有确认资料的商品问答、无资料商品边界、未绑定 H3C 手册的跨商品引用拒绝、两款 Lenovo 平板的可核对规格对比。4 项均到达预期终态；商品问答返回 3 个同一确认文档修订的引用，无资料与未绑定资料场景均未产生越界引用。详细脱敏记录见 `.deploy/thesis-evaluation/mcp-ai-service-runtime-recheck-20261222.json`。
- 复核中仅商品问答调用模型 1 次；模型输出未作为人工金标准。临时 MCP Key 已撤销，6 条本轮任务与会话记录已清理，清理后活动 Key 为 0。完整 20 项未在本轮重跑，评测状态仍为 `runtime_evidence_partial`。
- 严格未执行商品图片抓取、写入或展示；未执行公网、Cloudflare、Vercel、生产发布或数据库迁移，也未改变 `ready`、`quality_gate_passed` 或 `production_enablement`。

## 2026-12-22 MCP 回归续验与运行边界

- 使用当前工作树运行 MCP 定向回归：`test_mcp_readonly.py`、`test_mcp_analytics_policy.py`、`test_mcp_transport_guards.py`、`test_mcp_console.py`，结果 `69 passed`。覆盖工具 scope、owner 过滤、客服 case 生命周期、非金额 SQL 在 `EXPLAIN` 与执行前拒绝、结果字段与金额内容过滤。
- 20 项契约题集结构为 `20` 项；既有完整协议报告记录 `37/37 pass`，但其运行证据对应旧源码哈希 `DDCFB660…`。当前源码哈希为 `81E8AAC1…`，两者不一致，因此旧协议结果不作为当前工作树的最新运行验收。
- 当前数据库只读发现 `5` 个任务仍为 `waiting_input`。为避免重启 API、Worker、MCP 打断这些会话，本轮没有重建或重启容器，也没有清理这些记录。当前 MCP 容器继续运行旧镜像；当前源码的单测通过不等于该镜像已加载当前代码。
- 未绑定文档边界已有独立实跑证据：H3C LA2608 手册未绑定到 Lenovo TB321FU，运行没有引用该文档；该证据见 `.deploy/thesis-evaluation/mcp-ai-service-runtime-recheck-20261222.json`，但其镜像亦需在安全重建后重测。
- 商品图片抓取、写入和展示均未执行。MCP 题集维持 `runtime_evidence_partial`；需先确认/处理上述待输入任务，再基于当前源码重建相关本机服务并重跑协议题集，模型答案仍须人工评分。

## 2026-12-22 MCP 完整复跑收口

- 上一节关于旧镜像和源码哈希不一致的结论已由后续安全重建后的完整复跑取代。复跑报告为 `.deploy/thesis-evaluation/mcp-ai-service-full-rerun-20261222.json`，使用官方 MCP `2.3.0` Streamable HTTP `ClientSession`，覆盖 20 项题集及目录样本、任务终态和清理检查，共 `37/37 pass`、`0 fail`。
- 当前运行态复核显示 API、Worker 和独立 MCP 容器中的关键 MCP 源文件摘要与工作树一致；匿名 POST `/mcp` 返回 `401 MCP_CREDENTIAL_INVALID`，符合必须使用个人 MCP Key 的边界。报告中的临时 Key 已全部撤销，本轮创建的任务、会话和客服记录已按精确 ID 清理。
- `evaluation/thesis/mcp-ai-service-v1.json` 继续保持 `runtime_evidence_partial`。协议、权限、任务状态机和资料边界已完成运行证据，但模型回答仍需按人工复核维度填写事实正确性、证据支持、范围正确性和拒答边界，不能把 `37/37` 直接写成模型质量通过。
- 本轮及此前本次 MCP 验收均严格不执行商品图片抓取、写入或展示；未执行公网/WAN、Cloudflare、Vercel、数据库迁移和生产发布。

## 2026-12-22 自动路由组合边界修复

- 发现带有订单/物流/售后与联网排查的组合问题，会因“客服”和“知识”两个顶层目标重复而回退到人工选线，未进入客服内部的只读目标编排。修复 `backend/src/zhanggui/orchestration/auto_router.py`：当请求已经包含客服业务目标时，故障排查词不再被错误提升为独立知识线路；具体子目标仍由客服能力按既有语义规则解析。该修复不绑定具体商品、问法或样例。
- 修复后本机工作台对“查询设备订单物流，提供联网故障排查依据，并检查售后资格”以确定性方法路由到 `service`，没有再次出现“请选择处理线路”。由于当前 `admin` 没有业务客户授权，服务随后安全停止并返回“当前身份没有可用的业务客户范围”，不是订单事实查询成功。脱敏证据见 `.deploy/thesis-evaluation/auto-router-composite-local-20261222.json`。
- 本轮重建并启动 API、Worker 与 SSH 隧道；API 健康检查保持 `ready`。未重启前端，未改变数据库数据，也未执行自动化测试。公网域名仍先经过 Cloudflare Access 邀请登录，未获得公网应用会话，因此本条只作为本机源码运行证据，不替代公网验收。
- **自动路由回答类型回传**：此前自动路由汇总只保留子线路文本和引用，未向 `decision_summary` 回传 `answer_kind`，界面可能把模型回答显示为“未记录”。现按子线路类型合并为 `model`、`extractive_fallback` 或 `mixed`。本机已用 Tenda AC8 V5.0 资料问答回读 `answer_kind=model`、`decision_summary.answer_kind=model`、模型调用 `1` 次和 `1` 组证据；证据见 `.deploy/thesis-evaluation/auto-answer-kind-local-20261222.json`。该条是类型契约验证，不外推答案质量。
- **自动路由引用编号对齐**：发现组合汇总仅重排引用元数据，没有同步正文中的 `[n]` 标记。现按每个文本块声明的引用编号重映射其正文标记，不改变未关联引用元数据的方括号内容。修改后重建并替换本机 API、Worker；容器内两份 `auto_router.py` SHA-1 均为 `e94b9267a0f5dbe2fda91400fe6319f3fc355adb`，API 健康且 `/healthz=ready`。随后真实模型调用一次，任务 `bcefb738-1ac8-45ee-879d-f12156fbed6e` 完成，模型调用 `1` 次；正文两个引用标记、文本块引用号及来源卡片均为 `1`。该样本的映射为 `1→1`，不能证明非恒等编号偏移分支；详细边界见 `.deploy/thesis-evaluation/auto-answer-kind-local-20261222.json`。未运行自动化测试、未部署公网、未改数据库。
- **订单词路由回归收紧**：组合路由修复后进一步将客服判定限制为明确订单查询、物流或售后目标，避免只因“订单”字样把订单数量统计导入客服。本机问数问题“统计去年订单数”实际确定性路由到 `analytics`，完成并返回 `ORDER_COUNT`，模型调用 `0` 次；证据见 `.deploy/thesis-evaluation/auto-router-analytics-local-20261222.json`。随后以相同当前源码复核复合客服请求，仍确定性路由到 `service`，但因当前身份没有业务客户范围而失败关闭，证据见 `.deploy/thesis-evaluation/auto-router-composite-local-20261222.json`。两条只证明当前本机路由与拒绝边界，不代表公网行为或全量业务质量。

## 2026-12-22 MCP 当前镜像续验

- 按当前工作树重新构建并启动独立 MCP 容器；容器内 `157` 个 Python 源文件与工作树一致，镜像匿名 POST `/mcp` 返回 `401`。本轮定向 MCP 回归重新执行为 `69 passed`。
- 本轮尝试通过本机应用登录取得真实 owner 的临时 MCP Key，但 API 返回 `AUTHENTICATION_REQUIRED`，说明该路径要求可信网关身份；没有伪造网关 Header、Cookie 或 owner，也没有签发 Key。因此此前 `37/37` 报告不扩写为本次镜像上的新鲜完整协议证据。
- 最后只读快照为活动 MCP Key `0`、活动任务 `0`、`waiting_input` 任务 `6`；全部待输入记录保留。MCP 题集继续保持 `runtime_evidence_partial`，需在真实受邀入口可用时复跑认证协议；模型答案仍须人工评分。
- 本轮未执行商品图片抓取、写入或展示，也未执行公网/Cloudflare、Vercel、数据库迁移或生产发布。脱敏证据见 `.deploy/thesis-evaluation/mcp-runtime-refresh-20261222.json`。

## 2026-12-22 MCP 官方协议完整续验

- 对上轮验收脚本的 `submit()` 调用参数进行修正后，通过官方 MCP `2.3.0` Streamable HTTP `ClientSession` 对当前独立 MCP 容器重新运行 31 项运行检查；结果 `31 pass`、`0 fail`。首轮脚本因调用参数错误只执行到 3 项并安全清理，不作为服务失败证据。
- 本轮覆盖授权工具发现与 scope 隐藏、有资料/无资料商品问答、未绑定资料范围、同类商品对比、动态多商品品牌候选、任务结果 owner 隔离、客服上下文和 `waiting_input` 续接、取消终态、非金额问数、金额拒绝、未支持时间过滤拒绝及结果字段最小化。歧义场景从当前数据库动态选取 `华为 / digital`（17 个目录型号），MCP 目录搜索返回 3 个候选；未将单商品品牌误当成歧义样本。
- 本机真实 MCP 请求使用隔离签发的有限期 Key；临时 Key 均撤销，验收 run/session/case 按精确 ID 清理。验收前后活动任务均为 0，`waiting_input` 数保持 6，未删除或改写原有待输入任务。报告为 `.deploy/thesis-evaluation/mcp-runtime-acceptance-20261222.json`。
- 有确认资料商品任务实际返回 `answer_kind=model`，但运行检查只证明协议、路由、权限、状态机和资料范围行为，不证明模型答案事实正确性或证据充分性。因此 `evaluation/thesis/mcp-ai-service-v1.json` 继续保持 `runtime_evidence_partial`，模型输出仍需人工逐题复核。
- 商品图片抓取、写入和展示全部未执行；公网链路、Cloudflare、Vercel、数据库迁移和生产发布也未执行。本轮不修改 `ready`、`quality_gate_passed` 或 `production_enablement`。

## 2026-12-22 MCP 重建后验收收口

- 按运行源码指纹重建独立 MCP 镜像并通过 `Start-Mcp.ps1 -Build` 启动；本机入口为 `http://127.0.0.1:8011/mcp`，匿名 POST 仍返回 `401`。API、Worker 的运行文件与工作树一致，MCP 重建后重新加载当前 `auto_router.py`。
- 重建后的官方 MCP `2.3.0` `ClientSession` 复跑仍为 `31 pass`、`0 fail`；报告更新为 `.deploy/thesis-evaluation/mcp-runtime-acceptance-20261222.json`。临时 Key、run、session、客服 case 和 case command 均完成精确清理。
- 前端 `npm run build` 通过，后端 MCP 定向回归 `69 passed`。`mcp-ai-service-v1.json` 已登记最新运行报告，但仍为 `runtime_evidence_partial`，因为模型答案尚未逐题人工评分。
- 本轮只重建并开启本机 MCP；未重启 API/Worker、未迁移数据库、未修改 Cloudflare、未部署 Vercel，商品图片任务保持不执行。

## 2026-12-22 MCP 对比与未绑定资料断言强化

- 更新 `scripts/mcp-runtime-acceptance.py`：比较样本从实时目录动态挑选同类且双方均有已确认可比较值的共同规格，问题明确询问该规格；新增断言检查输出同时包含双方型号与规格标签。未绑定文档场景新增引用 ID 排除断言。
- 使用官方 MCP `2.3.0` Streamable HTTP ClientSession 在独立 MCP 容器运行强化后的完整验收：`33 pass`、`0 fail`。实际对比为 Lenovo TB321FU 与 Tab K11 Gen 2 的存储规格（256GB UFS 4.0 与 128GB UFS 2.2）；未绑定文档 ID 不在返回引用中。
- 临时 Key 已撤销，任务、会话、客服 case 和命令记录已按精确 ID 清理；活动任务 `0→0`，既有 `waiting_input` 保持 `6`。报告为 `.deploy/thesis-evaluation/mcp-runtime-acceptance-20261222.json`。
- 题集与 MCP 页面已更新运行检查计数；题集仍为 `runtime_evidence_partial`，两个模型回答的人工评分尚未完成，不能将 `33/33` 解释为模型质量全通过。图片任务、公网链路、Cloudflare、Vercel、迁移及生产发布均未执行。
- 已建立 `evaluation/thesis/mcp-ai-service-human-review-v1.json`，只包含实际返回 `answer_kind=model` 的两道回答及对应引用，四项评分为空并附填写说明；待评分后再决定是否更新整体模型质量结论。
- MCP 页面计数同步为 `33/33`；前端容器按当前源码重建并重启，首页与实际 MCP 页面模块资源均返回 HTTP 200，模块内容含新计数。
- 验收报告新增 `contract_case_results`，20/20 契约题逐项通过；两个串行模型候选任务共 2 次模型调用，最后一次执行耗时合计约 45.03 秒，单任务调用上限为 12，且两次均报告完整 usage。该计量仅是本轮运行样本，不代表全局模型质量或成本结论。

## 2026-12-22 MCP 当前重建实例最终复跑

- `Start-Mcp.ps1 -Build` 按当前源码指纹重建并启动独立 MCP 容器。端口保护机制发现 `8011` 已占用后选择宿主机 `18011`，容器内部仍使用 `8011`；本机入口 `http://127.0.0.1:18011/mcp` 匿名 POST 返回 `401`。
- 验收脚本改为支持 `MCP_ENDPOINT` 与 `MCP_REPORT_ENDPOINT` 分离，避免在容器内错误访问宿主机映射端口。当前实例最终复跑结果为 `33/33`、`0 fail`，契约题 `20/20`；两个模型候选任务共 `2` 次模型调用，耗时约 `48.19s`。
- 运行前后活动任务为 `0→0`，既有 `waiting_input` 保持 `6`，临时 MCP Key、验收任务、会话、客服 case 和命令记录均完成精确清理。API、Worker、MCP 关键源码文件与工作树摘要一致，MCP 构建源指纹与镜像记录一致。
- 验收脚本只读摘要比对 `catalog_categories`、`catalog_products`、`catalog_skus`、`catalog_spec_attributes`、`catalog_spec_values`、`catalog_document_links`、`knowledge_ingest_documents`、`knowledge_ingest_revisions` 8 张表；验收前后行数与 SHA-256 摘要一致。该证据覆盖商品目录和知识元数据，不代表对外部订单库做了全表快照；MCP 暴露工具不含订单写操作。
- 前端生产构建通过；MCP 页面显示 `33/33`，模型人工评分仍待填写，题集继续保持 `runtime_evidence_partial`。商品图片、公网/Cloudflare、Vercel、数据库迁移、提交和推送均未执行。

## 2026-12-22 MCP 人工评分完成

- 用户确认本轮两个模型候选答案的四个维度全部为 `pass`；已将 `evaluation/thesis/mcp-ai-service-human-review-v1.json` 更新为 `human_review_completed`，两题共 8 个评分均为 `pass`。
- `evaluation/thesis/mcp-ai-service-v1.json` 状态更新为 `human_review_completed`。该结论限于 20/20 MCP 契约案例运行通过及本轮两个模型候选答案完成评分，不扩展为 20 道模型答案全部人工评分，也不改变项目其他发布/生产门禁。
- MCP 页面阶段 4 文案同步反映协议 `33/33`、契约题 `20/20` 和两个模型回答评分全 pass；图片、公网/Cloudflare、Vercel、数据库迁移仍未执行。
- 前端类型检查首次发现 `AppSelect.vue` 使用 `watch` 但未导入；补齐 Vue `watch` 导入后，前端生产构建成功，容器已重建。本机 MCP 懒加载模块返回 HTTP 200，实际资源包含阶段 `33/33`、`20/20` 和两题人工评分全 pass 文案；阶段 4 不再使用 partial 样式。
