# 真实流式输出与安全取消协议验收

> 后续修复与发布前验收见 [取消修复及检索优化](cancellation-release-20261207.md)：匿名认证状态码、取消 Turnstile 等待和 SIGKILL/响应丢失缺口已继续处理。下文保留本次验收时的历史结果。

日期：2026-12-07。基于 `9e771c1` 之后的工作区源码及本轮新增验收用例；未提交、推送或发布公网版本。

## 验收结论

核心取消协议通过本轮分层验收：真实模型正文增量、断流续读、取消幂等、取消与完成事务竞争、租约恢复、取消后历史正文清理、原件访问限制及浏览器停止按钮均有运行证据。不能据此宣称原计划 27 项故障场景全部完成真实环境验收，也不能宣称供应商已经停止远端推理或计费。

身份路径为隔离测试身份经本机 Nginx → production API → Worker → 云端数据服务。浏览器使用仅监听回环地址的临时身份代理，凭据保留在代理服务端；未关闭 production 认证。此路径不等同于 Cloudflare Access OTP、Turnstile 或公网 JWT 全链路登录验收。

## 实际执行结果

| 层级 | 结果 | 证据与边界 |
| --- | --- | --- |
| 后端全量回归 | 460 passed、1 skipped、12 warnings，13.76 秒 | `python -m pytest backend/tests -q --disable-warnings`；保留既有告警，不宣称零告警 |
| 跳过项 | 客服 MySQL opt-in 测试 | `test_service_mysql_integration.py` 未启用环境开关；另行执行真实 MySQL 专项，不将两者混称为同一用例 |
| 前端类型与构建 | 通过 | `npm --prefix frontend run build` 内含 `vue-tsc --noEmit` 与 Vite；未引入新依赖 |
| 前端契约与真实事件回放 | 通过 | `verify-delivery-client.mjs`：合成取消/RAF/旧快照契约及 3 份真实 SSE 记录，最终状态和块与后端快照一致 |
| 真实 MySQL 取消专项 | 26 项及另行 2 项并发竞争通过 | `verify-cancellation-mysql.py --execute` 与 `--execute --race-only`；专属 owner 平台记录均清理 |
| 真实 MySQL checkpoint | 通过 | `verify-checkpoint-mysql.py --execute`：批量写入、隔离、回滚、跨进程挂起恢复、交付原子性及取消收口 |
| 浏览器 | 通过限定范围 | 看到真实未完成正文；单独验证提交回执到达前点击停止、立即冻结、最终已取消；刷新后不恢复取消正文，任务详情显示已取消 |
| 非提前交付兼容 | 通过 | 恢复 Token 开关为 false 后完成一次真实知识请求，返回最终答案且没有 `content.delta` |
| 身份隔离 | 通过限定范围 | 其他 owner 的任务与 SSE 均返回 404；取消任务不能取得 PDF 访问资格 |
| 空白诊断 | 通过 | `git diff --check` 无空白错误；Git 提示现有 LF/CRLF 转换警告 |

最初回归失败为旧 heartbeat 测试替身仅接收两个参数，与新增控制参数不兼容。本轮修正替身签名，没有因此修改生产 heartbeat 行为。新增 `test_cancellation_protocol.py` 覆盖控制 watcher、flush fence、协作退出、模型流关闭异常、分支取消、同步线程迟到结果及资料/授权 guard。

## 真实模型与 HTTP 小样本

使用 Tenda AC10 V4.0 已发布手册，只读检索和模型回答，不启动文档入库。

| 场景 | 提交回执 | 首段正文 | 全程到终态 | 取消回执 | 取消意图事件到取消终态 |
| --- | --- | --- | --- | --- | --- |
| 正常生成并中途断开 SSE 后续读 | 762ms | 17.36s | 30.08s | — | — |
| 首段正文后并发发送两次取消 | 765ms | 9.74s | 12.45s | 739ms，两次均返回 cancelling | 1.75s |
| 首段正文后取消并停止 Worker、恢复 | 737ms | 13.13s | 20.88s | 730ms，两次均返回 cancelling | 6.83s |

正常任务收到 7 批真实 `content.delta`；两个取消任务各在收到 1 批正文后执行停止。取消意图事件之后没有新 `content.delta`、`content.completed` 或 `block.upsert`；最终 result 为空，从零重放不公开原正文。原始审计事件保留。

Worker 停止样本中，停止后任务仍为 cancelling；只对本测试 owner 的该任务提前设置租约过期，再启动 Worker，恢复为 cancelled，attempt 保持 1。6.83 秒包含 Docker 启停及验收脚本操作，不代表自然 TTL 到期时延，也没有证明 SIGKILL 和真实网络分区。

上述少量样本不构成 P95/P99、压力测试或延迟承诺。流式改善正文出现后的连续反馈；本轮仍观察到约 10～17 秒的首段等待。

## 27 项矩阵对应证据

序号对应 `cancellation-protocol-report.md` 中的原始矩阵。“受控”指替身/故障注入，不能替代所有外部组件的真实故障。

| 序号 | 项目 | 本轮状态 |
| --- | --- | --- |
| 1 | 正常真流 | 真实 HTTP、模型、向量检索及浏览器已验证 |
| 2 | 生成中停止 | 真实 HTTP 首段后取消；浏览器另行验证回执前停止及终态，未以同一点击证明首段后浏览器停止 |
| 3 | RAF 缓冲停止 | 前端受控回调测试通过：dispose 后迟到绘制不生效 |
| 4 | 重复停止 | 真实 HTTP 并发两次取消、MySQL 幂等及前端状态契约通过；未做浏览器双击故障注入 |
| 5 | Cancel 超时 | 未做真实网络超时注入；冻结及旧快照防护有前端受控证据 |
| 6 | 回执丢失 | 未做响应丢弃注入；持久化取消及重复请求已验证 |
| 7 | 停止后断网 | 未做浏览器断网注入；独立取消后的 Worker 收口已验证 |
| 8 | 单纯 SSE 断线 | 真实断开并按游标重连成功，没有生成额外取消事件 |
| 9 | 取消先提交 | 真实 MySQL 行锁竞争、四模式终态裁决通过 |
| 10 | 完成先提交 | 真实 MySQL 行锁竞争与前端完成先胜出契约通过 |
| 11 | 取消与失败 | 真实 MySQL 四模式失败竞争及模型关闭异常受控用例通过 |
| 12 | 等待输入竞争 | 真实 MySQL 四模式 waiting/abandon、版本及历史清理通过 |
| 13 | lease 失效 | 真实 MySQL fence 与 Worker 失租受控取消通过；未做真实网络分区 |
| 14 | 旧 attempt | 真实 MySQL 旧尝试写入被拒及前端版本过滤通过 |
| 15 | Worker 退出 | 真实 Docker stop/start、专属任务加速租约过期恢复通过；未做 SIGKILL |
| 16 | buffer 未提交 | 关闭门禁、尾段丢弃、flush fence 与 guard 失败受控用例通过 |
| 17 | 模型关闭异常 | 关闭抛错受控用例通过；不协作关闭超时和供应商停止计费未验证 |
| 18 | 同步调用 | 真实本机线程在 buffer 关闭后返回，迟到交付被拒；未声称强制终止 Milvus 线程 |
| 19 | 多分支 | Worker 下 TaskGroup 三分支取消受控用例通过；未重复运行完整业务组合取消 |
| 20 | 客户撤权 | 统一服务 publication guard 与 EventBuffer 受控用例通过；未修改真实客户授权 |
| 21 | 文档撤回 | 生成后发布复核和 guard 受控用例通过；未撤回真实文档 |
| 22 | SKU 关联变化 | 统一服务 line/scope guard 受控用例通过；未修改真实 SKU 关联 |
| 23 | 取消后重放 | 真实 HTTP、MySQL 审计保留与重放内容投影通过 |
| 24 | 刷新恢复 | 浏览器刷新、任务详情及前端迟到快照契约通过 |
| 25 | 多会话 | 前端其他 run 事件隔离与 owner 隔离通过；未做浏览器双会话并发切换 |
| 26 | PDF 访问 | 已取消任务的真实 HEAD 被拒，未放宽 completed/current revision 限制 |
| 27 | 非提前交付兼容 | 真实关闭 Token 后正常完成；取消收口四模式另有真实 MySQL 证据 |

## 数据与生命周期恢复

- 订单 200 行、明细 232 行、物流 134 行、售后 29 行，验收前后四表内容哈希一致。
- 只创建验收身份专属平台会话、任务及授权；真实 HTTP/浏览器和 MySQL 专项记录已按各自 owner 清理。
- 原 PDF、知识发布状态、SKU 映射和索引没有通过本轮操作改动；没有执行 OCR、入库或索引重建。
- 临时 Token 覆盖已撤销；重新创建后的 API、Worker 实际读取 `KNOWLEDGE_TOKEN_DELIVERY_ENABLED=false`、入库 false、production 认证。
- 本机 frontend、api、worker、tunnel 恢复停止；OCR 和 ingest 始终停止。云端 mysql、etcd、minio、milvus、elasticsearch 恢复停止；共享 `zg-gateway` 仍运行，不关闭 ECS 或其他项目。
- 临时身份代理已停止、浏览器验收页已关闭；镜像保留用于后续启动，没有全局清理或删除数据卷。

## 保留问题与发布边界

1. 未携带可信身份的本机 production API 按现行实现返回 `503 AUTHENTICATION_UNAVAILABLE`，确实拒绝读取，但文案及状态码容易误导为认证服务故障。验收脚本最初按 401/403 断言失败，核对源码后按实际既有契约记录；本轮没有扩展为认证接口改造。
2. 公网 Access OTP、Turnstile、JWT 撤销、取消响应丢失、真实断网及不协作清理超时仍需补验。不能据本轮将公网 ready 标为 true。
3. 独立知识正文提前交付仅临时开启验收，没有永久启用。统一服务敏感正文仍显式禁止逐 Token 提前公开。
4. 本轮未提交、推送或部署 Vercel/Cloudflare；本机运行镜像曾临时更新验收，结束后服务停止。原始响应、凭据和截图保留在忽略的 `.deploy/cancellation-acceptance-20261207/`，不进入公开报告或 Git。
