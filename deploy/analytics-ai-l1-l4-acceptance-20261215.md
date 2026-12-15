# L1–L4 云端部署与验收记录

日期：2026-12-15。此轮按用户授权将未提交的当前源码部署至已有 Vercel 项目、本机 API/Worker 与既有 Cloudflare 入口，并在服务器现有数据服务上做受控只读验收。没有提交或推送 Git。

## 发布版本与运行状态

- 前端 production deployment：`dpl_AayF3cTNyhZcqDPeYa7XCVjLPxvc`，`READY`；前端来源是本机未提交源码的直接上传，不是 Git SHA。
- Vercel 稳定项目域 `zhanggui-ask-data.vercel.app`：匿名 `403`，带现有源站检查凭据读取 `200`。匿名用户经 `ask.takagihub.online` 返回 Cloudflare Access 登录重定向 `302`。
- 已按 Vercel 项目的实际公开构建参数重建前端：`vue-tsc` 与 Vite 7.3.8 通过，801 modules。检查 deployment 的 144 个文件中有 143 个可与本地源码逐项比对，全部匹配；其余为部署脚本生成的公开构建参数文件 `.env.production`，不包含后端密钥。
- Cloudflare Worker 版本：`d5d88fbd9d9b4eb280f40080dbef3152`。四个发布模块 readback 与本地源码一致。
- 后端镜像 `zhanggui-backend:local`：`sha256:da63716aa7a805305d2299a0f7805fd78504f6445a279c3fa4b5dd67fb49e323`；源码指纹 `a4507c7e263b3cd23c88f527bcb63c80bc9a7bc28748bdf8b1164dfa8df2ad30`。
- 本机 API、Worker、SSH tunnel 健康；云端 MySQL、etcd、MinIO、Milvus、Elasticsearch 的既有连接检查通过。API 和 Worker concurrency 均为 3。
- API 和 Worker 实际读取到 `ANALYTICS_DETERMINISTIC_ENABLED=false`、`ANALYTICS_COMPACT_CONTEXT_ENABLED=false`、`KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED=false`、`KNOWLEDGE_RERANK_BUDGET_ENABLED=false`、`KNOWLEDGE_INGEST_ENABLED=false`。未因小样本验收打开算法或入库开关。
- Vercel 唯一部署域由 Vercel SSO 保护，因此发布资源通过稳定项目域完成受控回读，不把 SSO 的 `302` 当作应用故障。公开资源 JS SHA-256 为 `799b39f3d109249585089ae0e531bbd253f934a2975fef3b62210ce14c9c5b06`，与本机生产构建完全匹配。

## 验收结果

### L1：确定性问数

- 云端 Meta 与只读 DW 题集 8/8 支持题通过，结果表与批准参考查询一致；6/6 不支持题正确不命中确定性编译器。
- 覆盖批准的 GMV、AOV、订单数、购买数量、下单客户数五项指标；GMV `279159.5`、AOV `2427.473913043478`、订单数 `115`、购买量 `622`、下单客户数 `20`。
- 支持题延迟中位数约 `1.13s`。无模型、Embedding、Milvus、ES 请求。
- 空集合、金额全 NULL、缺维表映射、今年/跨年边界和完整持久任务链仍待验收；未写业务库来造样本。

### L2：原/紧凑上下文

- 三类固定 SQL 题分别使用原/紧凑上下文生成一次，6/6 查询结果均与只读参考结果匹配；提示词字符数略减。
- 真实云端模型等待：原模式中位 `11.34s`，紧凑模式中位 `56.89s`，紧凑模式最大 `95.78s`。均请求并返回 `group/auto`，实际底层物理模型身份不透明；样本只有三题且单轮，不能把延迟差异归因成稳定算法效果。
- 紧凑模式没有提速证据。API 和 Worker 配置继续关闭；生产逻辑保持原路径。
- 隔离边界检查覆盖上下文预算超限、保留原问题、不完整指标字段拒绝。Provider 中断与输出截断未做真实故障注入。

### L3：混合检索与预算重排

- 使用真实 Embedding、Milvus 和重排服务，对 Tenda AC10 V4.0、ASUS FA507NU、Lenovo ThinkVision T27i-30 做 baseline、budget、hybrid、both 四种配置，共 12 次检索；没有生成回答模型调用。
- 12 次都返回 5 个片段，授权范围及关系复核通过；检索总耗时 `1.27–2.26s`，重排阶段 `0.59–0.94s`。
- 执行顺序固定，后续查询存在 embedding 缓存预热，且没有人工 gold labels；这些数据不能证明检索质量或速度提升。全库、超四修订、无词面命中等边界没有完整云端对照。两个 L3 开关继续关闭。
- 隔离测试覆盖词面/RRF 不扩候选、预算限制、重排超时/provider 错误回退、用户取消传播。

### L4：调度、前端状态及 SSE

- 经本机可信网关边界同时提交一个知识任务和一个问数任务。两项真实云端任务均完成：知识在 `general` 通道，约 `18.79s`；问数在 `analytics` 通道，约 `25.09s`。提交分别约 `1.09s` 与 `1.00s`。
- 观测队列等待知识 `1252ms`、问数 `1218ms`；均符合创建到首次领取定义。任务通道、queued/started/snapshot、SSE 序号及游标续读一致；跨 owner 普通任务与 SSE 读取返回拒绝。测试创建的专属会话、任务及事件已清理。
- 前端事件 reducer 隔离验证覆盖排队/领取文案、排队时长、旧/重复事件、快照恢复、真实步骤标签、取消冻结和终态清空。后端专项回归集合共 `185 passed`、`18 warnings`。
- 此 HTTP 验收使用可信网关测试身份，不代表公网 OTP 或真人用户登录验收。未执行真实浏览器 OTP/Turnstile、网卡断线、Worker 重启、单并发部署、多副本公平性或失租故障注入。

## 证据与数据边界

- 公开记录表：[L1–L4 验收表](analytics-ai-l1-l4-acceptance-form.md)。
- 私有原始结果及校验文件保存在本机 `.deploy/l1-l4-release-20261215/`，不纳入 Git。
- L2 `l2-cloud-report.json`；L1 `l1-cloud-report.json`；L3 `l3-cloud-report.json`；L4 `l4-cloud-http-report.json`；公网回读 `public-readback.json`；Worker readback 摘要 `worker-readback.json`；前端 reducer 检查 `l4-client-report.json`。
- 交易数据未写入或变更；没有打开、生成、篡改或导入 PDF；未运行 OCR、知识入库或索引重建；没有执行指标更新。
- `ready=false` 保持不变。原因包括真人 OTP/Turnstile/会话撤销未完成、全故障矩阵未完成，以及 L2/L3 质量和性能收益未建立。
- 当前生产前端和后端已包含此次本机源码，但源码仍未提交/推送。后续自动 Git 部署不会自动取得这些未提交变更。
