# N1–N4 无PDF验收结果

日期：2026-12-15（Asia/Hong_Kong）；源码基线 `4005d35` 加当前未提交工作区。验收源码临时只读挂载，不代表生产镜像升级。

## 本轮修复和补充

- Compose API新增 `knowledge_artifacts:/data/knowledge-artifacts:ro`，对齐恢复预检实际读取目录；保留原件挂载，但本轮不访问原件。
- `verify-service-readiness.py` 增加 `--scenario all|service|knowledge|analytics`，允许修正环境后仅复跑失败场景；知识/问数必须显式 `--real-model`。记录实际决策摘要，不输出认证材料。
- 新增JSON缓存拒绝、决策摘要隐私用例，扩展否定与改口题集；新增选型存储/事实指纹Node契约及隔离合成浏览器脚本。
- 临时容器原 `/tmp/zhanggui-src` 路径使指标策略查找 `/tmp/resources`，导致 `METRIC_POLICY_INVALID`；统一 `/backend/src` 和 `/backend/resources` 后策略加载及问数成功，未修改业务指标。

## 实际证据

| 层次 | 结果 | 范围 |
| --- | --- | --- |
| Python定向回归 | 137 passed，10个明确指定模块 | 路由、摘要、缓存、管理统计、模型传输、兜底、取消、checkpoint、结果块、知识范围；全量pytest未执行 |
| Node客户端 | 7组通过 | 选型存储、统计校验、文本渐显、事件交付、取消回执、流续读、网关取消保护，均隔离替身 |
| 前端 | vue-tsc / Vite build通过 | 本轮当前源码；没有发布 |
| 浏览器 | 1440×900 / 1280×800 / 760×900 / 390×844通过 | 实际TextBlock/CitationBlock/DecisionSummary组件，合成分片与本机方案刷新回读；非完整应用 |
| MySQL+Milvus+ES | 37已发布、2035切片；字段98/98；指标18/18；ES171/171 | 当前发布版本与投影逐项一致，“华东”1命中；不代表相关性评分通过 |
| N1预检 | 11候选全部不可恢复 | 对应修订目录不存在，固定JSON产物缺失；未审批或恢复 |
| 服务只读 | 2轮，每轮5场景通过 | 无授权、否定目标、物流/资格、写拒绝、注入拒绝；SSE顺序/重读及跨身份404 |
| 真实知识 | 13.03秒，当前发布版本引用有效 | 1样本，extractive_fallback；不宣称模型正文质量或TTFT通过 |
| 真实问数 | 35.18秒，结果与数仓直接聚合一致 | 1有效样本，1模型调用；能力执行32.93秒，6917已报告Token；不报告稳定p95 |
| 数据安全 | 交易四表内容hash不变，临时平台记录清理 | 订单200、明细232、物流134、售后29保持；没有业务写操作 |
| 服务恢复 | 本机6个掌柜容器exited，云5个数据容器exited | zg-gateway仍running；未关闭ECS，未操作其他项目 |

首轮服务场景耗时（秒）：2.61 / 5.98 / 8.23 / 3.82 / 3.68。第二轮：2.51 / 4.33 / 5.23 / 2.31 / 2.35。最后两项为预期拒绝；混合场景不能合并成普通成功请求的性能分位数。

路由题集19条目标均匹配预期，另有3条写请求、3条明确注入及独立入口校验。有限题集不证明任意自然语言或Prompt注入均被覆盖。安全依然依赖后端授权、订单归属、发布版本与取消栅栏。

浏览器四档均检查来源图标同排、无外层横滑、冻结阻止迟到分片、失效清空、2px实线键盘焦点、减少动效和方案刷新回读。全部网络限于隔离loopback静态资源，拒绝业务/媒体/原件和外网。未进行PDF点击或预览。

## 未完成与数据缺口

- N1：10个最新索引失败及1个失效处理租约没有可恢复缓存；执行器、真实重放和发布后对账尚未实现/验收。17 needs_ocr、17 queued 保留，不为清空待办自动处理。
- 目录仍4型号、13项适用规格中3项unknown、3型号无默认图；图示资产0。不编造资料、实拍或图示，继续蓝图/未知兜底。
- N2：知识正文质量、固定证据标注集和候选模型的同条件质量/延迟比较未完成；真实知识1样本为摘录兜底，比例不能推广到总体。
- N3：完整方案页面与真实型号映射变更时的端到端续办仍需验收；本轮仅存储/事实逻辑和核心服务链通过。
- N4：完整聊天页上滑/跟随、真实网络断连、SIGKILL、真人OTP/Turnstile和掌柜应用会话撤销未完成，保持ready=false。

## 复用入口和证据位置

- `scripts/verify-service-readiness.py --execute --scenario service`：真实运行库服务链，含临时平台记录及清理。需按Compose网络运行，不能用根dotenv的旁路数据库代替。
- `--execute --real-model --scenario analytics` 或 `knowledge`：显式付费/模型调用授权后使用；挂载源码到 `/backend/src`、资源到 `/backend/resources`。
- `node scripts/verify-selection-readiness.mjs`：无业务网络的选型和摘要契约。
- `node scripts/build-readiness-browser.mjs` 后运行 `scripts/verify-readiness-browser.py`：需要已存在Chrome和Playwright依赖，不自动下载。只创建隔离静态服务器，finally关闭浏览器与服务器。
- 私有证据：`.deploy/readiness-audit-20261215/`；合成界面证据：`.deploy/readiness-browser/`。这些日志、截图不提交。

未生成、改写、复制、预览或打开PDF，未运行被禁止的两组PDF测试。未启动OCR/入库，未迁移、重建索引、审批恢复、提交、推送或部署。
