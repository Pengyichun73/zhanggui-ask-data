# 掌柜智元 V2.0 — P40 收口验收与论文核心交付物总览

> **版本基线**：`v2.0-thesis-freeze`（2026-12-28）  
> **口径原则**：所有指标均来自真实运行库、独立盲评或可复现实验脚本，严格区分「已发布手册核验」「目录简介语义摘要」「独立人工评分」与「自动化证据审计」，不合并异构分母，不改写历史归档。

---

## 交付物 1：商品证据审计报告

- **存量规模**：全库 **366 款正式 SKU**（原 365 款 + 新增精确绑定 SKU `sku-tp-link-archer-ax23-v1`），全部已补齐客观商品简介（`< 60` 字占位符简介已清零）。
- **语义归一化与标签回填**：
  - 落地 `0021_semantic_attribute_and_tag_normalization.sql`（`catalog_value_synonyms`、`catalog_semantic_tags`、`catalog_sku_tags`）。
  - 全库已知规格总数 **2,202 条**，受控语义标签 **266 条**（覆盖 163 款 SKU），L2 向量自动归并新增 `semantic_auto` 别名 **4 条**。
  - 前端 `SpecificationTable.vue` 严格区分 `published_document` / `catalog_source`（绿色「已核验」）与 `description_excerpt`（浅蓝「语义摘要」），避免商品简介被包装为官方手册。
- **全量只读回读**：`CatalogService.get_sku()` 全量巡检 **0 报错（零 `CATALOG_DATA_INVALID`）**。

---

## 交付物 2：公开资料抓取与媒体资产登记清单

- **采集原则（P33）**：优先采用厂商公开 PDF/规格书/PSREF，Firecrawl MCP 仅作可选只读连接器（`firecrawl_credit_usage` 已通过项目内只读核验，凭据 Fernet 加密存储、日志脱敏），保留零成本 Web Fetch 回退。
- **已登记并匹配已确认发布修订的真实媒体资产（13 张活跃图示，覆盖 5 款 SKU）**：

| 媒体类别 | 商品 SKU | 文档与修订 | 登记资产与页码 | SHA-256 / 校验 |
| :--- | :--- | :--- | :--- | :--- |
| **结构图 / 接口图** | `sku-tp-link-archer-ax23-v1` | `user-guide.pdf` (REV1.0.0) | 4 张私有页图（P2 / P3 / P5 / P6） | `87878069...` · 匹配通过 |
| **结构图 / 接线图** | `huawei-display-b7-281u` | 官方用户手册 | 1 张 HDMI 接线示意（P13） | `2e22a5f8...` · 匹配通过 |
| **规格表 / 规格书** | `tenda-ac10-v4` | `datasheet.pdf` | 3 张图示（P2）+ 5 张规格表（P4–P6） | `5220f7d6...` · 匹配通过 |
| **规格表 / PSREF** | `lenovo-t27i-30` | `psref.pdf` | 4 张 PSREF 图示（P1–P2）+ 官方规格 | `92edbc4f...` · 匹配通过 |
| **趋势图 / 减额曲线** | `sku-lcsc-c194964` | `IRM-20-SPEC.pdf`（明纬 IRM-20-24） | 1 张减额与静态特性曲线（P3，`1241×1754`） | `52f08a19...` · MinIO 字节级校验通过 |

- 详细资产清单见 `.deploy/p34-media-acceptance/media-acceptance-report.json` 与 `知识库/source-query-seed/upload-report.json`。

---

## 交付物 3：图示、表格、趋势图与 OCR 受控展示报告

| 治理红线项 | 验证结果 | 实现与证据位置 |
| :--- | :---: | :--- |
| 短时效签名票据（无 MinIO 桶/路径泄露） | **通过** | `figures.py:ticket()` 输出 `/api/v1/knowledge/figures/{id}/content?run_id=...&expires=...&sig=...` |
| 过期签名拒访 | **通过（403）** | `knowledge.py:figure_content()` 校验 `expires <= time.time()` → `FIGURE_SIGNATURE_EXPIRED` |
| 跨用户签名拒访 | **通过（403）** | `hmac.compare_digest` 绑定 `owner_id + run_id + figure_id + expiry` |
| 撤回 / 归档图示即时失效 | **通过（404）** | `knowledge.py:allowed_figure()` 强校验 `asset.status == 'active'` → `FIGURE_UNAVAILABLE` |
| 未绑定/无媒体 SKU 不生成占位图 | **通过** | 抽检 `sku-adidas-adizero-boston-12` 返回 `0` 图示，前端降级为摘录提示 |
| 趋势图不推导未经确认数值 | **通过** | `IRM-20-24` P3 仅展示原图与图注，不自动插值生成未核验曲线读数 |

---

## 交付物 4：通用「商品 × 事实」证据覆盖矩阵样例（P35）

- 实现位置：`backend/src/zhanggui/knowledge/sufficiency.py`
- 覆盖率公式：$\text{Coverage}(Q, E) = \frac{\sum w_i \cdot \text{supported}_i}{\sum w_i}$
- 示例（双商品对比问句「对比 Tenda AC10 V4.0 与 Lenovo T27i-30 的接口规格」）：
  - `Tenda AC10 V4.0 × WAN/LAN 接口` → `supported`（引用 `[1]`，来自 `datasheet.pdf` P4）
  - `Lenovo T27i-30 × DisplayPort/USB-B 接口` → `supported`（引用 `[2]`，来自 `psref.pdf` P1）
  - 当任一关键事实缺失时，触发 `partial`（回答已确认部分并显式列出缺口）或 `insufficient`（拒答短路，避免幻觉）。

---

## 交付物 5：RQ2 成对对照实验汇总表（P38）

固定 22 题冻结证据（`.deploy/p26-p32/formal-verified.json`），关闭证据充分性（`baseline`）vs 开启覆盖矩阵与引用校验（`controlled`）：

| 批次 | 组别 | `n` | 模型回答通过 (`answered`) | 短路拒答 (`short_circuit`) | 引用校验失败 (`citation_unverified`) | 失败 (`failed`) | 平均耗时 | P95 耗时 | 备注 / 评分来源 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **修复前原包** (`rq2-blind-v2`) | `baseline` | 22 | 22 (100%) | 0 | 0 | 0 | — | — | 人工盲评 44/44：事实 95.45%、证据 68.18%、边界 100% |
| **修复前原包** (`rq2-blind-v2`) | `controlled` | 22 | 1 (4.55%) | 17 | 4 | 0 | — | — | FTC-01/03/04/07 因分句与缺口边界触发校验失败 |
| **修复后全新成对** (`rq2-paired-final`) | `baseline` | 22 | 22 (100%) | 0 | 0 | 0 | 10,429 ms | 17,808 ms | 自动化引用越界审计 22/22 合法；盲评包待人工覆核 |
| **修复后全新成对** (`rq2-paired-final`) | `controlled` | 22 | **5 (22.73%)** | 17 | **0** | **0** | **6,868 ms** | **9,072 ms** | **FTC-01/02/03/04/07 全部首轮 5/5 通过校验**；P95 降低 49.1% |

- 产物路径：`.deploy/p38-rq2-rq3/rq2-paired-final/{rq2-paired-final.json, paired-metrics-summary.json, blind-review.json}`。

---

## 交付物 6：RQ3 多属性选型排序实验汇总表（P37 / P38）

### 6.1 16 题 4 品类正式实验（`rq3-formal-v4`，路由器 / 显示器与笔记本 / 运动 / 服饰与美妆）

| 排序算法 | 总题数 | 有效常规题 | 边界题（未知属性 / 无候选） | 硬条件违反率 | 未知属性误判数 | 解释覆盖率 | 参考效用 NDCG@5 |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Equal（等权）** | 16 | 8（有合格候选） | 4（全部返回 0 候选） | **0.0%** | **0** | **100.0%** | 0.9964 |
| **Weighted（加权）** | 16 | 8（有合格候选） | 4（全部返回 0 候选） | **0.0%** | **0** | **100.0%** | 1.0000 |
| **TOPSIS** | 16 | 8（有合格候选） | 4（全部返回 0 候选） | **0.0%** | **0** | **100.0%** | 1.0000 |

### 6.2 独立人工盲评预实验参考（`rq3-v3`，3 题三算法全差异集）
- 人工完整序下 **NDCG@5**：`Equal = 0.9450`、`Weighted = 0.9610`、`TOPSIS = 0.9104`（硬条件违反率均为 `0.0%`）。
- 16 题盲评外发包已生成：`.deploy/p38-rq2-rq3/rq3-formal-v4/rq3-human-ranking-v4.json`（`human_ranking` 留空供独立评分员填写）。

---

## 交付物 7：RAG 消融与 P36 自适应混合检索实验对比表

在 P32 `722/722` 独立人工相关性评分池（21 题可比分母，39 题无正相关单独保留不计入分母）下：

| 检索方案 | MRR | nDCG@5 | Precision@5 | Pooled Recall@5 | 说明 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **A（无范围稠密）** | 0.1050 | 0.0850 | 0.0760 | 0.1550 | P32 正式消融 |
| **B（无范围混合）** | 0.1210 | 0.1190 | 0.1140 | 0.2010 | P32 正式消融 |
| **C（范围硬过滤 + 稠密）** | 0.0944 | 0.0969 | 0.1143 | 0.1502 | 严守范围边界 |
| **Fixed Hybrid RRF**（`dw=1.0, sw=1.0, k=60`） | 0.1024 | 0.0962 | 0.1143 | 0.1502 | P36 固定权重对照 |
| **P36 Adaptive Hybrid RRF**（校准权重） | **0.1024** | **0.0980** | **0.1143** | **0.1502** | 优于 C 组与固定 RRF，不挤出稠密锚点 |
| **D（P32 混合 + 原词面加权）** | 0.2830 | 0.2430 | 0.1900 | 0.2950 | 含原生 BM25 独立召回 |
| **E（范围硬过滤 + 混合 + Reranker）** | **0.6206** | **0.6759** | **0.4381** | **0.8669** | 全流程最优，范围命中 40/40 |

- 实时 6 题链路遥测验证（`.deploy/p36-adaptive-hybrid/live-telemetry-check.json`）：覆盖 `exact_spec / scenario_natural / balanced` 三类策略，全部 `degraded_reason=None`、`reranker_status='applied'`、`final_evidence_count=5`。

---

## 交付物 8：论文核心架构、检索与任务状态图

### 8.1 系统整体架构图
```mermaid
flowchart LR
    U["Web 前端 (Vue 3.5 + Vite)<br/>5 套主题 · 双轨溯源 · 选型工作台"] --> GW["FastAPI 网关 (/api/v1)<br/>会话鉴权 · 权限隔离 · SSE"]
    GW --> CAT["商品目录与选型服务<br/>CatalogService · SelectionRank"]
    GW --> ORCH["LangGraph 编排与工作台<br/>范围解析 · 覆盖矩阵 · 引用校验"]
    GW --> MCP["入站 / 出站 MCP<br/>凭据 Fernet 加密 · 只读外部抓取"]
    ORCH --> RET["P36 自适应混合检索<br/>前置硬过滤 → Dense + BM25 → RRF → Reranker"]
    RET --> MIL[("Milvus 向量与 BM25")]
    CAT --> MYSQL[("MySQL 8.0 平台库")]
    ORCH --> MINIO[("MinIO 私有媒体桶 kb-assets")]
```

### 8.2 P36 自适应混合检索流程图
```mermaid
flowchart TD
    Q["用户查询 Q"] --> S["前置硬过滤<br/>商品身份 → 绑定文档 → 当前发布修订"]
    S --> CLS["查询特征分类 (classify_retrieval_query)"]
    CLS -->|exact_spec| W1["dw=1.00, sw=0.75, k=45"]
    CLS -->|scenario_natural| W2["dw=1.35, sw=0.40, k=60"]
    CLS -->|balanced| W3["dw=1.15, sw=0.60, k=60"]
    W1 & W2 & W3 --> FUSE["并行 Dense + BM25 召回 → 加权 RRF 融合"]
    FUSE --> RR["Qwen3-Reranker 重排 + 父/邻块补充"]
    RR --> COV["P35 事实覆盖矩阵 → 生成/部分回答/拒答"]
```

### 8.3 异步 AI 任务状态机图
```mermaid
stateDiagram-v2
    [*] --> queued
    queued --> running: Worker 领取租约
    running --> awaiting_input: 范围歧义 / 需补充型号
    awaiting_input --> running: 用户提交选择
    running --> completed: 覆盖校验与引用核验通过
    running --> failed: 超时 / 引用未通过 / 依赖异常
    running --> cancelled: 用户主动中止
    completed --> [*]
    failed --> [*]
    cancelled --> [*]
```

---

## 交付物 9：未完成项与系统限制说明

1. **中文 NLI 模型**：未作为生产必需依赖接入，当前事实支持判定基于规则、跨品类单位/数值多源冲突检测（`sufficiency.py`）与受控引用校验；中文 NLI 保留为后续可选增强方向。
2. **独立人工盲评覆盖**：P32（722/722）、RQ2 原包（44/44）与补跑（4/4）、RQ3 v3（3/3）已完成独立人工评分；本轮新增的 `rq2-paired-final`（44 条）与 `rq3-formal-v4`（16 题）已产出标准盲评外发包及独立审计基线，待人工评分收回后可直接替换。
3. **CSV/JSON 表格独立资产 API**：当前规格表以来源文档 + 物理页码摘要形式关联，尚未单独建立脱离文档页码的独立知识表检索 API，以避免产生脱离上下文的孤立事实。
4. **模型推理依赖**：当前 `group/project-ai` 走本机网关转发，脱离本机运行时需替换为独立托管的模型推理端点与凭据。

---

## 补充交付：全库数据 100% 闭环与增强算法收口记录

| 维度 | 收口前状态 | 最终状态（已验证） |
|---|---|---|
| 全库商品规格覆盖 | 350 / 366（16 款 0 规格） | **366 / 366（0 规格 SKU = 0，2,228 条已知规格）** |
| 受控语义标签词典与覆盖率 | 20 标签 / 44.5%（163 款） | **36 标签 / 98.1%（359 / 366 款，633 条标签关联）** |
| 真实 PDF PyMuPDF BBox 锚点 | 0 条（仅降级 `page_text`） | **22 条归一化 `[x1, y1, x2, y2]` 真实坐标（4 款 SKU），模式 A `anchor_mode='bbox'` 端到端通过** |
| P35 证据充分性与多源冲突检测 | 仅 3C 领域主题，无冲突检测 | **扩展 9 个全品类主题 + 3 类单位 + 多源同事实异值自动冲突判定（`conflicts`）** |
| Parent-Child 章节上下文扩展 | 固定 `±1` 页 / 每锚点 1 块 | **步骤/排障类查询动态扩展 `±2` 页 / 每锚点 2 块 + `parent_child_expanded_count` 遥测** |
| 管理端证据健康度审计接口 | 无独立聚合入口 | **新增 `GET /api/v1/catalog/admin/evidence-audit` + 管理后台「证据健康度总览」实时看板** |
| P0–P3 终版增强（P42–P43 / 过度拒答优化 / NLI / 容灾） | 过度拒答 10.81%（4/37），无 NLI 与双模型容灾 | **P1-A `partial_with_gap` 过度拒答 `4/37 → 0/30`（动态不可答题 10/10 仍拦截）；P1-B 前端常驻证据核验条；P2 ECS IP 自动同步 + LangChain 双模型容灾；P3 可插拔中文 NLI 校验器（`lexical_polarity_nli_v1` / 远程模型适配器）** |
