# 真实流式与安全取消实施计划

> 后续状态：实施后的授权验收已记录在 [2026-12-07 验收报告](cancellation-protocol-acceptance-20261207.md)。以下“不测试、不操作容器”描述属于原实施阶段边界，本轮验收使用了用户后续授权。

基准与本地 HEAD：`9e771c1`。本轮禁止测试、构建、真实请求、容器操作和发布；不修改实际 `.env`、业务实体、DDL 或测试代码。原有未跟踪设计资产保持不动。

## 现状与缺口

- FastAPI cancel 返回 `{run_id,status}`；MySQL 保存任务及事件。会话→case→run 是普通写路径锁序；claim/stale recovery 当前先锁 run，需要统一。
- `complete_run` 仅针对 auto 拦截 cancelling；`fail_run` 及 waiting-input 竞争不统一。取消恢复路径的 reset、case 和 pending-input 清理不同。
- Worker 只有 lease/3 heartbeat，没有单独取消读取。buffer flush 的 fencing 错误可能跳过主动取消收口。
- TextDelivery 异常退出仍等待 pump，可能刷新残留；EventBuffer 没有关闭入队门禁。
- 前端取消提前修改权威状态，失败时恢复 running；renderer、最终快照与业务回调没有统一冻结边界。独立客服使用另一组 client/view，需要同步适配。
- 历史 SSE 会从零回放取消前的正文。消息恢复可能再次显示已取消的选项。PDF 仍要求已完成任务的正式引用，必须保留。
- 源码已有 TaskGroup、astream/aclosing、attempt fence，不重写这些组件。知识正文开关仍关闭。

## 修改清单与阶段

1. Repository：统一 `_finalize_cancelled`；完成/失败/等待输入在同一行锁事务内裁决；所有恢复路径复用收口并保持 session→case→run 锁序。仅清理指向当前 run 的 pending input。
2. Worker：每个活跃执行增加 1s 主键控制读取，与续租分离；区分用户取消、lease lost、执行失败和 shutdown；关闭缓冲后收口，不重新执行模型。
3. Delivery：关闭后拒绝入队；取消丢弃未提交数据、取消 receipts；TextDelivery 仅正常结束 flush。保持 64/32/100ms。
4. 前端：Run 局部取消控制状态、同步 dispose RAF、入口和最终赋值双重冻结、独立带超时 POST；继续消费控制事件和游标，权威终态决定是否恢复完整结果。
5. 恢复：取消/失败/中断历史内容替换为同序号 reset；过期快照不得复活终态。取消任务不获得引用/PDF 授权。
6. 统一服务/客服：继续使用 TaskGroup 取消子任务及 SqlCheckpointSaver fence；放弃等待输入与运行停止分开；case 只在当前 run 仍具有更新资格时回到 open。
7. 流式准备：保留批次资料 guard、最终复核及非流式路径；统一服务敏感正文保守关闭逐 Token，独立知识开关仍需后续验收后人工启用。
8. 观测/文档：白名单日志记录取消阶段及单调耗时，提供人工验收矩阵，所有场景均标记待人工验证。

## 权威迁移

queued→cancelled；running→cancelling→cancelled；waiting_input 使用 abandon 校验后 cancelled。completed/failed/cancelled/interrupted 不被迟到请求改写。取消先持久化则迟到成功、失败或等待输入不能胜出；完成先提交则取消返回 completed。当前 owner/attempt/有效 lease 是执行方写入前提；过期恢复只收口，不调用 capability。

## 边界与回退

用户停止不等于断开 SSE；取消不关闭会话、不解决服务问题、不撤销已提交业务操作。本期取消终态仍清空结果，不持久化部分答案；既有可见文字不可保证撤回。同步线程与远端推理不保证立即停止，依靠 fence 禁止迟到发布。

保留 `KNOWLEDGE_TOKEN_DELIVERY_ENABLED=false`。回退正文流只关闭该开关，必要时再关闭渐进交付；保留取消事务修复，不删除 checkpoint/审计事件。配置变更需要以后人工重新创建匹配的 API/Worker，本轮不操作。
