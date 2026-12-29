# 2026-12-17 发布与验收记录

本次完成 Git 推送、本机前后端重建和 SSH 重连观察。L2 SQL 质量门禁未通过。

## N2 人工金标准更新

2026-12-17 产品负责人已在聊天中确认两项跨能力案例人工确认表的全部选项合理，并接受为正式预期。该签核仅适用于 `catalog-to-manual-two-targets` 和 `service-technical-without-order-write`，已记录在新版 `evaluation/service/n2-cross-capability-v2.json`。它不扩展到其他题目，也不改变 L2 质量门禁、全库事实评分或总体 `ready=false` 结论。

## 发布

- Git 远端 `master`：`ccf5caa75a0803b236cf0fa955588bc158c10d92`。
- 本机 `zhanggui-backend:local`、`zhanggui-frontend:local` 的 OCI revision 均为 `ccf5caa75a0803b236cf0fa955588bc158c10d92`。
- API、Worker、Frontend 已按该 revision 重建并运行。
- API：`http://127.0.0.1:18080/healthz` 返回 200。
- Frontend：`http://127.0.0.1:5190/` 返回 200。
- API 与 Worker 运行配置：`LLM_MODEL=group/project-ai`，`KNOWLEDGE_INGEST_ENABLED=false`。
- SSH tunnel 保持原容器运行，未重建。未执行数据库迁移、知识入库、OCR 或索引重建。

## L2

- 使用硅基流动 `Qwen/Qwen2.5-7B-Instruct` 完成修正后的单轮评估。
- legacy：2/4 正确。
- compact：2/4 正确。
- deterministic：1/1 正确。
- 总体状态：`comparison_failed`。
- 失败原因是模型生成了未批准的投影、错误年份处理、不存在的列或错误的查询结构；不能报告 L2 质量门禁通过。
- 私有报告：`.deploy/analytics-l2-20261217/fixed-suite-rerun.json`。

## SSH 重连观察

- 在不停止 `zhanggui-offline-tunnel-1` 的情况下终止容器内 SSH 子进程。
- 日志记录 `tunnel_disconnected attempt=0 exit=0`，随后记录 `tunnel_connect attempt=1`。
- 新 SSH 子进程恢复运行；13306、19530、19200、19000 四个本地转发恢复监听。
- 隧道健康检查连续成功，API 与 Worker 未因该次重连重启。
- 本次只证明一次受控临时断线恢复，不覆盖 ECS 停机、公网 IP 变化或主机密钥变化。

## 结论

部署已完成，但 `ready=false` 保持不变。L2 质量收益未建立，不因本次部署宣称算法验收通过。
