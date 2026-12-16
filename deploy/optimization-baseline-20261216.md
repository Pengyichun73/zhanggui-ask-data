# AI 优化阶段 0：版本与运行状态复核

核对时间：2026-12-16 Asia/Hong_Kong。此记录是 2026-12-15 基线的追加复核；此前记录保留其原始时点，不与本次运行数据合并。

## 源码与发布指纹

| 层 | 当前证据 | 结论 |
| --- | --- | --- |
| Git | `master` HEAD `3e3ce565f5127eeac0a6d616c798356874115d68`；工作区仅有评估脚本、验收脚本、报告和状态记录未提交修改 | 已提交应用源码可明确识别；当前未提交文件不纳入本次生产代码 |
| Vercel | Production 为 `READY`，commit SHA 与 Git HEAD 一致 | 前端部署与 Git 源码提交一致；最新前端代码来自 Git，不是本机直传 |
| 后端镜像 | API 和 Worker 共用镜像 ID `sha256:ff5ce4c37c339da5107ee06d815c36d9800ad66d122fe643cc3921f6d9a52576`；容器 OCI revision 为上述 Git SHA；应用源码指纹与 `backend-build.json` 一致 | 本机 API/Worker 运行镜像对应 Git HEAD |
| Worker | Cloudflare 当前活动 Worker 版本 `cd98b12c-291c-48f6-92cb-896a284093ac`；与私有 `release.json` 中的发布版本一致 | 版本指针一致；不可将旧 `completion-report.json` 中的历史 Worker/Vercel 版本当作当前发布状态 |
| 受限代理 | 运行中 origin `/ _ops/ready` 指纹为 `f9ca645215ce03d4c31660a3d5ebc65586156f9ef574afbd473a23dffcc5ef3c` | 与本地发布计算指纹及私有 release 记录一致 |
| 公共源码/配置 | 当前 public fingerprint `0eb80a8c918b931cbe8f4f9b8952651cdb2ad85975541645c0567ab564ab109e` | 与私有 release 记录一致 |

Vercel 部署 ID、访问策略和 Worker/后端配置凭据留在私有部署记录，不复制到本报告。当前工作区未提交改动未包含前端或后端业务源码；不要将工作区整体状态误报为“全部改动已发布”。`ready=false` 保持。

## Tunnel 与服务

- 公网 Tunnel `zhanggui-local-backend` 当前 Cloudflare 状态为 `healthy`；本机 `cloudflared /ready` 返回 HTTP 200、4 条就绪连接，origin 受限代理指纹正常。
- 项目 API、Worker 容器运行；API `/healthz` 返回 HTTP 200。
- 应用到 MySQL、Elasticsearch、Milvus 的既有只读连接检查通过。
- Worker 队列只读汇总：2 条 `waiting_input`，没有 `queued`、`running` 或 `cancelling` 任务。没有暂停或改写用户任务。

## BM25 与向量数据

- Milvus 服务端 `2.5.27`，应用运行配置 `KNOWLEDGE_NATIVE_BM25_ENABLED=true`、`KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED=true`；重排预算、确定性问数、紧凑问数上下文均关闭，入库关闭。
- 应用在线知识查询的 dense 集合 `zg_knowledge_chunks_v2`：2,035 行，`dense_vector` 索引，状态 `Loaded`。
- 原生 BM25 集合 `zg_knowledge_bm25_v1_20261215`：2,035 行，包含 `bm25_text`、`sparse_vector` 与 `knowledge_bm25` 函数，dense/sparse 索引均存在，状态 `Loaded`。
- BM25 集合配置及生产开关在 API 当前运行配置中读取一致；代码保留查询失败回退至 dense 的路径。此处只核对配置、集合结构和数量，不重新执行检索题集。
- 冷快照 `F:\ZhangguiBackups\milvus-20261215\cold-final-20261215` 存在 3 个归档，合计 76,581,353 bytes；逐文件 SHA-256 与同目录 `SHA256SUMS` 一致。逻辑备份名 `zg_post25_bm25_20261215` 来自既有执行记录，本次没有重新读取远端备份对象、写入备份或执行恢复演练。

## 阶段结论与下一步

阶段 0 的发布、运行配置、Milvus 集合及快照核验完成。Tunnel 原已恢复且当前健康；本次没有重复启动、重启容器、修改真实 `.env`、变更 BM25 开关或写入业务数据。

下一项进入 P1：使用冻结人工签核题集重新验收 dense/BM25/hybrid 及多目标答案和引用。失败题按查询分解、范围、证据召回、排序与生成分别归因；任何范围违规、dense 关键证据回归或多目标遗漏都不算通过。后续仍保留 L1 边界、L2 充分配对、N1 恢复、L4 故障、公网真人认证及 GA 发布门禁。
