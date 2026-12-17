# 2026-12-18 发布与算法验收记录

## 人工确认

产品负责人已确认人工表中的全部选项合理，并接受以下两项作为正式金标准：

- `catalog-to-manual-two-targets`
- `service-technical-without-order-write`

该确认只覆盖两项跨能力案例，不代表全库事实答案或总体模型质量已经通过。

## 本次发布

- GitHub `master` 与本次运行源码提交：`d7dbbf336db1d5bf6844b47a3434a511acade6ce`。
- API、Worker 和 Frontend 均按同一最终提交重新构建；SSH Tunnel 保持原容器，不重建。
- 部署前确认没有 `queued`、`running` 或 `cancelling` 任务。
- API `/healthz` 返回 200，API 与 Worker 健康运行。
- 知识入库保持关闭，模型路由保持 `group/project-ai`。
- 未执行数据库迁移、OCR、知识入库或索引重建；没有修改业务数据。

## L3 稀疏证据回退

- `backend/tests/test_knowledge_retrieval.py` 与 `backend/tests/test_multi_goal_retrieval.py` 定向回归：`32 passed`。
- 重排超时回退保留 dense 基线，并最多保留一个已经通过准入的 sparse 锚点；`top_k=1` 仍优先 dense。
- API 容器内合成超时探针通过，源码指纹与发布源码一致；该探针没有调用模型、向量服务或业务数据库。
- 线上重排服务的真实故障注入尚未执行，不能据此宣称全库质量或真实故障矩阵完成。

## 问数与总体状态

- 已冻结并校验当前批准的问数范围：L1 支持题 `8`、不支持或歧义题 `6`、L2 固定题 `4`。
- 范围冻结不等于全量业务题集；全量自然语言问题覆盖、逐题质量评分和稳定延迟收益仍未完成。
- `ready=false` 保持不变。

## 回滚

- 本机旧后端镜像保留为 `zhanggui-backend:before-eefc31e`。
- 代码回滚使用同一 Git 发布流程；运行容器只替换当前项目 API、Worker 和 Frontend，不影响共享 ECS、SSH Tunnel 或数据卷。
