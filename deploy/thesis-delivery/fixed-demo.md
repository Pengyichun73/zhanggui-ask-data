# 固定只读演示

演示只复述已经落盘的快照，不重新调用模型，不创建会话、任务或密钥。入口固定为 `https://ask.takagihub.online/#/catalog`。`ready`、`quality_gate_passed`、`production_enablement` 保持 false。

## 知识问答

- 固定问题：Tenda AC8 V5.0 有几个 WAN/LAN 网口，速率规格分别是什么？
- 证据：`.deploy/thesis-evaluation/n2-knowledge-readiness-phase3.json`
- 已记录结果：真实应用会话，run 终态 completed，模型调用 1 次，引用指向当前发布 revision。
- 资料未覆盖时沿用既有口径：MU-MIMO 保持“未提供”，知识页保留“现有资料未覆盖 MU-MIMO”。不现场推测参数。

## 问数与回退

- 固定问题：统计2025年第一季度各地区的销售总额（按地区名称分组），返回地区名称和销售总额。
- 证据：`.deploy/thesis-evaluation/n2-analytics-readiness-phase3.json`
- 已记录结果：run 终态 completed，模型调用 4 次，只读 SQL 已执行，业务写入为 0。
- 范围对照使用 `.deploy/thesis-evaluation/baseline-v3.json`：支持范围内 8/8 匹配，不支持问题 6/6 回退。演示时不再提交新问数。

## MCP 边界

- 使用 baseline-v3 的 `mcp_readonly`：源码契约 12、运行时检查 24、公网检查 11，当前报告构建的协议调用为 0。
- 不发放新密钥，不把三类检查合并成准确率或 SLA。

## 演示时必须说明

- Compact 相对 Legacy 的稳定延迟收益未证明。
- 79 个历史知识版本没有合格恢复对象，未执行回滚。
- 554 个型号中 550 个缺少已确认资料、553 个缺少列表图片。
- 第二个客户身份的 owner 隔离和真实 WAN 恢复都未完成。
