# 2026-12-18 发布与算法验收记录

## 人工确认

产品负责人确认人工确认表中的 **9 项全部勾选且合理**，并将下列两项跨能力案例作为正式金标准：

- `catalog-to-manual-two-targets`
- `service-technical-without-order-write`

该确认项及金标准只覆盖这两项跨能力案例，不代表全库事实答案或总体模型质量已经通过。

## 本次发布

- GitHub `master` 与本次运行源码提交：`6393c9ff281b3add9f313481ac573343d45acb3a`。
- API 与 Worker 部署了该提交；Frontend 源码未受本次后端改动影响，沿用此前版本；SSH Tunnel 保持原容器，不重建。
- 部署前确认没有 `queued`、`running` 或 `cancelling` 任务。
- API `/healthz` 返回 200，API 与 Worker 健康运行。
- 知识入库保持关闭，模型路由保持 `group/project-ai`。
- 未执行数据库迁移、OCR、知识入库或索引重建；没有修改业务数据。

## L3 稀疏证据回退

- 知识相关定向回归：`83 passed`；API 容器合成重排故障矩阵：`8/8 passed`。
- 最多三目标受限分解的只读运行探针将问题解析为 2 个已发布修订、3 个目标，每个目标仅绑定一个修订；未调用模型、向量服务或写入业务数据。
- 重排回退保留 dense 基线并最多保留一个已准入 sparse 锚点；`top_k=1` 优先保留 dense。合成故障矩阵没有注入真实线上重排服务故障。
- 线上重排服务的真实故障注入尚未执行，不能据此宣称全库质量或真实故障矩阵完成。

### 最新 API revision 限定实流复核

- 在 `6393c9ff281b3add9f313481ac573343d45acb3a` 容器上重新运行两项已签核跨能力只读流程及三个手册答复样本，共 4 次模型生成。
- 两台设备各使用 5 条本机型已确认资料证据，文档指纹不同；跨类别规格比较被拒绝。客服技术答复成功，物流以 `CUSTOMER_SCOPE_REQUIRED` 阻断；客户数据库未打开，SQL 写入为 0。
- Lenovo 待机答复保留琥珀灯、待机和延迟前提；本轮无摘录兜底、平台业务写入、PDF/OCR、入库或索引重建。脱敏摘要：`.deploy/l3-release-20261218/current-runtime-accepted-cases.json`。
- 这项有限复核不完成 12 条历史模型答复及全库事实准确率的人工评分。

## 问数与总体状态

- 已冻结并校验当前批准的问数范围：L1 支持题 `8`、不支持或歧义题 `6`、L2 固定题 `4`。
- 范围冻结不等于全量业务题集；全量自然语言问题覆盖、逐题质量评分和稳定延迟收益仍未完成。
- `ready=false` 保持不变。

- 本次发布没有修改 L2 质量门槛；固定题集仍有错误结果，不能视为通过。

## 回滚

- 本机旧后端镜像保留为 `zhanggui-backend:before-eefc31e`。
- 代码回滚使用同一 Git 发布流程；运行容器只替换当前项目 API、Worker 和 Frontend，不影响共享 ECS、SSH Tunnel 或数据卷。

## 后续修复：`8902b9c`

- 已推送提交 `8902b9c5f17f8d558a309ac9a8895204c961072f`，API 与 Worker 当前都运行该 revision；API 健康，Worker 运行中。Frontend 与 SSH Tunnel 未更换。
- 修复硅基流动 Embedding/重排响应为 HTTP 200 但正文不是 JSON 时，原先解码异常未被归一化的问题。
- 定向回归 `25 passed`；实际 API 容器内 loopback 替身的不可用、非 JSON、超时、成功排序矩阵 `4/4 passed`。没有触达真实外部推理服务、数据库或业务写入。
- 该运行验证不注入线上重排提供方故障，也不改变 L2/全库答案质量结论。验证摘要：`.deploy/l3-release-20261218/provider-response-validation.json`。
- 当前回滚镜像标签为 `zhanggui-backend:before-8902b9c`；历史验收所列旧版本标签仍保留作历史发布记录。

## 后续修复：`8b41354`

- 提交 `8b4135400f8df97b798b7bb027554d2db4c1fea5` 已推送到 GitHub `master`，API 与 Worker 已按该 revision 重建并运行；API 实际端口 `18080` 和前端代理 `5190` 均返回 HTTP 200。
- SQL 结构守卫新增明确四位年份的过滤一致性检查：缺少年份过滤、年份不一致或以 `date_id` 范围替代年份字段时，在 EXPLAIN/执行前拒绝并进入既有有限修正流程。
- 定向 SQL 守卫与分析边界回归 `69 passed`；固定 L2 题集连续三轮只读复验为 legacy `12/12`、compact `12/12`、deterministic `3/3`，24 次模型请求均未触发重试。
- 前端容器和 SSH Tunnel 未更换，知识入库仍关闭，未执行迁移、OCR、索引重建或业务写入。随后更新过期 Harness 结果契约断言、分析图修正模型响应与检索 Mock 参数后，完整后端套件 **703 passed、1 skipped**；跳过项为需显式启用的 MySQL 集成。
- 当前仍未完成全业务题集质量、全库答案事实人工评分和真实线上重排提供方故障注入；总体 `ready=false`。
