# AI 优化阶段 0：版本、运行配置与证据基线

核对时间：2026-12-15 23:35 Asia/Hong_Kong。此记录汇总本轮只读回读及同日已归档验收材料；不同批次的数据不合并。未启动、停止或重建服务，未改运行开关、数据库或索引。

## 源码与发布

| 项目 | 当前证据 | 结论 |
| --- | --- | --- |
| Git 工作区 | `master`，HEAD `4005d35be4f57a389ca6523e82a2fa3e9cd5a3e7`；存在 L1–L4、N1–N4 实现及报告的未提交修改 | 当前源码不可由 HEAD 单独代表；所有现存改动需保留 |
| Vercel production | 最新部署 `zhanggui-ask-data-ipkyxfs9b-takagi0703s-projects.vercel.app` 为 `READY`，deployment metadata 未含 Git source/SHA；前一条带 Git metadata 的 production deployment 指向 `4005d35` | 网站有生产构建；最新构建无法追溯到精确源码 SHA，不能据此证明工作区所有改动已发布 |
| Cloudflare Worker | 最近已归档的活动版本为 `d5d88fbd-9d9b-4eb2-80f4-0080dbef3152` | 需在下一次发布前重新回读 Worker 模块与目标源码指纹 |
| 本机 API / Worker | 两容器运行，共用 `zhanggui-backend:local`，image ID `sha256:33c2067657643789c90b97e2b68b23799e6decb74e3e32b8321e9784e60c96ae`；运行配置 `APP_WORKER_CONCURRENCY=3` | 运行镜像没有与当前未提交工作区建立可验证的源码指纹关系 |
| 本机前端容器 | `zhanggui-offline-frontend-1` 已停止 4 天；本机 Vercel 生产域仍有独立部署 | 不把本机前端容器状态当作 Vercel 状态 |

## 公网与数据服务

- Cloudflare Tunnel `zhanggui-local-backend` 的上次控制面回读为 `down`、无连接；本机 `19590` / `19591` 无监听。当前 API 容器健康不等于公网源站可达。该状态是后续公网认证和 HTTP 验收的阻塞项；本轮没有尝试启动 Tunnel。
- API 与 Worker 运行配置：`KNOWLEDGE_NATIVE_BM25_ENABLED=true`、`KNOWLEDGE_HYBRID_RETRIEVAL_ENABLED=true`、`KNOWLEDGE_INGEST_ENABLED=false`；`ANALYTICS_DETERMINISTIC_ENABLED`、`ANALYTICS_COMPACT_CONTEXT_ENABLED`、`KNOWLEDGE_RERANK_BUDGET_ENABLED` 未显式设置，按应用默认关闭处理。
- Milvus 服务端 `2.5.27`；应用容器 PyMilvus `3.0.4`。本轮只读回读的 dense 与 BM25 知识集合各 2035 行，均已加载；Analytics columns 98 条、metrics 18 条，均已加载。BM25 collection/function/index 已存在。SDK 高于升级计划当时比较版本，下一阶段应按当前 SDK 与服务端组合复核兼容性，不做降级推断。
- 本机 OCR、入库和索引重建均未启动；本轮未读取或修改 PDF。

## 优化与验收证据对齐

- **L1**：五项批准指标的确定性编译与 8 个支持题、6 个不支持题、只读结果对账及边界证据已记录。生产开关保持关闭；持久任务完整取消/租约链路仍需补验。
- **L2**：至少两批不可合并的对照记录。早期 3 题批次中紧凑上下文较慢；后续固定路由批次原上下文 6/8、紧凑上下文 7/8，紧凑模式有结果分组错误且尾延迟更高。确定性计划样本 2/2、总耗时中位约 0.76 秒。网关未提供底层物理模型身份，也不能拆分 Provider 与网络耗时。紧凑开关继续关闭。
- **L3 / BM25**：已有人审 16 题与生产集合双路回读；近期 12 个正例中，dense 稳定命中 8 题、hybrid 10 题，hybrid 恢复 3 个 dense 漏项并回归 1 题，范围违规 0。另有离线候选并集模拟 11/12，不能视为当前代码或完整回答验收。候选并集/RRF 工作区源码仍需与运行镜像版本核对；重排预算继续关闭。Lenovo 多目标、双手册和完整答案引用质量仍待验收。
- **L4**：同日正式发布报告覆盖双任务队列与 SSE 游标续读；稍后的专项记录覆盖 shared/analytics/general 通道、取消竞态、失租 fencing 和 Worker 重启后过期租约重领。重启测试使用未注册合成能力并安全失败，只证明领取与 fencing，不证明业务能力恢复执行。阶段 4–5 目录未保存独立机器可读的 L4 原始结果 JSON；已有公开报告与专项记录可支持有限结论，后续应补齐结构化归档。
- **N1–N4**：总计划与专题报告已有代码、受控运行及界面验收证据，但工作区与当前本机镜像/公网版本未形成统一发布指纹。N1 缓存缺失仍应硬阻断自动恢复；N2 路由与答案质量需要人工校准题集；N3 映射/授权变化的端到端回归不足；N4 真人 OTP、登录时 Turnstile、掌柜应用级撤销及剩余故障矩阵未完成，`ready=false`。

## 阶段 0 结论与后续门槛

阶段 0 的盘点已完成，发现的差异已明确记录。下阶段开始前，应先处理公网 Tunnel 离线并验证恢复；在提交/部署工作区变更前，为 Git、Vercel、Worker、API/Worker image 和运行配置建立同一 release fingerprint。Tunnel 修复或新发布需在对应任务获得授权后执行，本记录不授权其操作。

优先顺序仍为：L3 回归题和多目标分解 → N2 质量校准 → L1 持久任务边界 → L2 可比 A/B → N1 单份恢复闭环 → L4/N3/N4 剩余验收 → 发布门禁。功能开关保持当前已回读状态，不因本阶段盘点而调整。

## 来源

- `deploy/ai-optimization-follow-up-plan-20261215.md`
- `deploy/analytics-ai-l1-l4-acceptance-20261215.md`
- `deploy/analytics-ai-l1-l4-acceptance-form.md`
- `deploy/analytics-ai-l2-l4-follow-up-plan-20261215.md`
- `deploy/knowledge-bm25-experiment-20261215.md`
- 私有原始材料：`.deploy/stage4-5-20261215/analytics-l2-stage4.json`、`.deploy/l1-l4-release-20261215/`；不复制原始问题、身份或业务数据至本文件。
