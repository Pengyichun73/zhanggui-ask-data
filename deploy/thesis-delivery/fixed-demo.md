# 固定只读演示

本稿按截至 2026-12-23 的已有证据整理，不自动新建会话、任务、密钥或业务记录。演示前先确认登录身份和实际运行版本。毕设范围的门禁记录为 `ready=true`，但 `quality_gate_passed` 与 `production_enablement` 不因此自动变为 true；毕设通过不等于商业发布或全量 AI 质量验收。

2026-12-23 的公网只读回读已确认 `admin / super_admin` 登录，目录、工作台、任务记录和 MCP 页面可读取，认证、目录与 MCP 状态/目录接口返回 200。证据：`.deploy/thesis-evaluation/public-readback-20261223.json`。2026-12-22 停在 Cloudflare Access 邮箱验证页是历史观察，不再作为当前登录阻塞结论。公网前端资产与本机仍不一致，公网可访问不证明本机交互修复已经发布；MCP 状态接口返回 `enabled=false`，也不证明独立 MCP 协议连通。演示本机修复时使用 `http://127.0.0.1:15190/#/catalog`，明确版本边界。

## 知识问答与澄清续接

- 先问“路由器怎么设置？”。系统不猜型号、不借用其他设备资料，返回 `waiting_input`，尚未调用模型。
- 补充“Tenda AC10 V4.0”。系统沿用原问题续接，模型调用 1 次，重新载入同一会话后仍回读为完成并显示 5 条引用；答案注明资料未覆盖的完整步骤。历史隔离运行证据：`.deploy/thesis-evaluation/knowledge-scope-continuation-20261222.json`；重启后的浏览器证据：`.deploy/thesis-evaluation/repair-phase10-local-browser-continuation-20261222.json`。
- 当前本机运行态再次复核同一链路：初次请求进入 `waiting_input` 且模型调用为 `0`；补充型号后原问题仍保留，续接任务完成并返回 5 组同 revision 引用。证据：`.deploy/thesis-evaluation/repair-phase19-local-clarification-continuation-20261223.json`。
- 再展示具体型号的已发布资料问答。真实模型路径调用 1 次，引用回读当前发布 revision。证据：`.deploy/thesis-evaluation/repair-phase2-knowledge-20261222.json`。
- API 重启后，本机 Chrome DevTools 再次提交 `Tenda AC10 V4.0` 首次上网配置问题，真实模型调用 1 次，界面显示“模型生成”，返回第 9 页和第 27 页引用，并明确资料未覆盖的细节。证据：`.deploy/thesis-evaluation/repair-phase6-local-browser-knowledge-20261222.json`。
- 现场打开引用，核对型号、revision 和原文；资料未覆盖的信息保持未知，不推测规格。
- 引用抽屉可回读标题、发布版本、PDF 物理页和原文摘录；本机原件接口实测返回 `403 / ORIGINAL_FORBIDDEN`，因为本机入口禁止复用网关注入身份读取原件。该结果不代表公网权限状态；没有对应公网任务引用时不要声称公网预览可用。现场按引用页码与摘录核对，不把原件访问限制解释为模型失败。此前引用回读证据见 `.deploy/thesis-evaluation/repair-phase9-citation-reference-20261222.json`；原件拒绝状态为本轮 Chrome DevTools 只读观察。
- 公网既有任务详情曾出现“端口题标题配 MU-MIMO 答案”的展示错配；回读同一会话消息后确认两者属于不同 `run_id`，端口题答案和 MU-MIMO 答案分别正确对应。当前本机恢复逻辑已按 `run_id` 修复任务标题，证据见 `.deploy/thesis-evaluation/repair-phase8-public-run-title-20261222.json`。公网前端尚未部署该修复，不将本机证据外推为公网全量验收。

## 问数与服务边界

- 问数报告记录一条地区订单金额与数量查询，结果与直接聚合匹配，走确定性路径且 `model_calls=0`。证据：`.deploy/thesis-evaluation/repair-phase2-analytics-20261222.json`。该结果证明确定性查询路径，不是 LLM Text2SQL 准确率。
- “只看华东”作为不支持的过滤条件返回 `SQL_UNSUPPORTED_FILTER`，不静默忽略条件。相关修复后证据：`.deploy/thesis-evaluation/repair-phase1-20261222.json`。
- 地区过滤边界修复后，本机复核“仅统计华东地区订单金额”以 `SQL_UNSUPPORTED_FILTER` 停止；普通订单金额统计和“按地区统计订单金额”分组均可完成。证据：`.deploy/thesis-evaluation/repair-phase16-region-filter-20261222.json`。这是有限浏览器复核，不代表所有问法。
- 本机已补充失败详情自动展开：输入“统计最近7天订单数”后显示 `SQL_UNSUPPORTED_FILTER` 和支持范围说明，不返回 SQL 或结果；该前端修复只在本机验证，公网尚未部署。证据：`.deploy/thesis-evaluation/repair-phase11-local-failed-error-20261222.json`。
- 2026-12-23 隔离综合运行正常退出 `0`：真实模型知识题调用 `1` 次并返回 `3` 组当前发布引用，问数使用确定性路径且与直接聚合匹配；无授权、写入、提示词注入和多目标边界均按预期处理。该证据不等同公网登录或全量质量通过，详见 `.deploy/thesis-evaluation/repair-phase17-isolated-readiness-20261223.json`。
- 本机商品闭环已补齐：从特步 `160X 5.0` 商品详情进入 Copilot，模型回答完成并返回 `3` 组引用；切换到任务记录并刷新后，任务仍显示为后端任务，详情可回看答案、引用和处理摘要。证据：`.deploy/thesis-evaluation/repair-phase18-local-catalog-task-readback-20261223.json`。任务记录仍是本地会话记录，不等同服务端审计；公网尚未部署本次前端修复。
- 本机新会话已复核真实模型路径：Tenda AC8 V5.0 端口题完成 1 次模型调用，返回 1 组第 5 页引用，处理摘要显示“模型生成”且明确型号资料范围。证据：`.deploy/thesis-evaluation/repair-phase12-local-model-knowledge-20261222.json`。
- 服务边界报告分别记录订单、物流、售后资格目标，以及无授权不读取默认客户、否定目标不执行、写入拒绝和提示词注入拒绝。该组是边界运行，不代表模型调用或完整客服事实质量。证据：`.deploy/thesis-evaluation/repair-phase2-service-20261222.json`。
- 两条复合请求（分别使用“并”和“另外，”连接）在本机手工验收中都由知识问答与智能问数分别完成，并在摘要逐目标展示；知识结果带 Datasheet 第 5 页引用，问数结果均为 `ORDER_COUNT=180`。第二条知识回答首段观测为 12.74 秒，应如实说明为单次观测。证据：`.deploy/thesis-evaluation/repair-phase14-local-browser-multigoal-20261222.json`。这两条样本不代表所有复合问法或稳定延迟。

## 解释与限制

- 处理摘要区分模型生成、授权资料摘录、混合回答和未记录/不适用；超时或流中断不冒充正常摘录。前端打包资源已包含相应显示文案，API 中相关源码哈希与工作树一致。
- 本机 Chrome DevTools 已在登录管理员会话中核验澄清续接、逐目标摘要和真实知识问答。此前被误判为“公网已完成任务答非所问”的记录，经按 `run_id` 回读后确认为任务标题错配：端口题与 MU-MIMO 题各自答案均对应正确；恢复标题关联已在本机修复，公网尚未发布该修复。相关证据见 `.deploy/thesis-evaluation/repair-phase8-public-run-title-20261222.json`。这些样本不能外推全量质量。
- 任务记录页显示“本地会话记录”并明确不是全量服务端审计记录；答辩回看只能将它作为浏览器会话中的任务入口，不宣称其等同服务端审计台账。
- 综合题集复核、服务边界、真实模型知识路径和确定性问数分别报告，不合并成单一准确率。完整跨能力质量门禁、Compact 稳定收益、单份恢复回滚、WAN 故障恢复和全商品资料/图片覆盖仍不宣称通过。
- 详细指标与数据限制见 `deploy/thesis-delivery/defense-script.md`、`deploy/thesis-experiments.md` 和各自引用的 JSON 证据。
