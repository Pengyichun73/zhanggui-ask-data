# P0—P2 运维与业务支线收口计划

- 版本：v1
- 日期：2026-12-30
- 范围：公网运维补验、前端残余验收、客服与问数只读支线
- 排除：跨账号隔离、论文实验、商品知识建设、退款、改址、支付、订单修改和真实客服外发

## 1. 当前状态

| 阶段 | 状态 | 已有证据 | 尚缺证据 |
| --- | --- | --- | --- |
| P0 | implemented_local / 公网待验收 | 白名单、健康、版本指纹、Worker 心跳、未知路由代码 | 已登录公网 JSON、ECS 镜像一致性、真实 HTTP 404 |
| P1 | verified_local / 公网页面待验收 | 商品手册横幅上下文写入、MCP 二次确认代码和前端构建 | 已登录公网页面回读 |
| P2 | 待实施 | 业务审查文档和现有客服/问数/任务代码 | 只读闭环、权限拒绝、等待输入、续读和取消 |

验收证据分为静态源码、本机运行、已登录公网、人工页面四层。本机构建通过不能替代公网验收。

## 2. P0 公网补验

| 编号 | 场景 | 通过标准 | 证据文件 |
| --- | --- | --- | --- |
| P0-01 | GET /backend/api/v1/analytics/schema-context | 白名单路径可按权限返回，非白名单保持拒绝策略 | .deploy/p0-p2/p0-public.json |
| P0-02 | Worker 健康 | 公网健康状态可读，状态与实际 Worker 运行一致 | .deploy/p0-p2/p0-public.json |
| P0-03 | 版本指纹 | API、Worker、ECS 镜像和目标 SHA 对齐，不能只比较本地 SHA | .deploy/p0-p2/p0-public.json |
| P0-04 | 未知 hash | 不存在的前端 hash 返回真实 404，不渲染演示目录 | .deploy/p0-p2/p0-public.json |
| P0-05 | 缓存失效 | 演示数据发布、撤回或解绑后不再返回旧可见性结果 | .deploy/p0-p2/p0-cache-invalidation.json |
| P0-06 | 失败请求 | 显示真实错误，不使用布局演示数据替代失败请求 | .deploy/p0-p2/p0-public.json |

P0 只有在 P0-01 至 P0-04 有公网证据、P0-03 有三端指纹、P0-05 使用授权演示数据时才标记 verified_public。只完成本机检查时保持“代码完成，公网待验收”。

不做：不改 Cloudflare 权限、不绕过认证、不清理全量缓存、不关闭鉴权制造假阳性。

## 3. P1 残余验收

### 3.1 商品手册咨询横幅

从商品详情进入“咨询此型号手册”后，回读会话并确认：

1. 会话保存品牌、完整型号和当前商品范围。
2. 页面显示“正在咨询：品牌 完整型号”。
3. 连续追问保持同一商品范围。
4. 切换新会话或退出商品上下文后旧横幅消失。
5. 资料不足时同时显示资料缺口和当前商品范围。

横幅必须来自会话上下文，不能从商品名称临时拼接，不能显示相近型号或未绑定资料。

### 3.2 MCP 调试区二次确认

打开调试区不得自动调用工具。确认框至少展示服务名称、工具名称、只读/写入属性、外部来源、脱敏参数摘要、审计说明和取消操作。

通过标准：未确认时无外部请求，确认后才调用，结果标记第三方来源，页面和日志不出现 Token、Authorization、Cookie 或 DSN，失败、超时和权限撤销分别显示。

P1 证据文件：.deploy/p0-p2/p1-residual-ui.json、.deploy/p0-p2/p1-mcp-confirmation.json。跨账号隔离标记 excluded。

## 4. P2 只读业务支线

P2 指原业务审查文档中的客服、问数、任务和 SSE，不代表论文实验阶段。

### 4.1 用户故事

| 编号 | 场景 | 结果 |
| --- | --- | --- |
| P2-01 | 查询本人订单 | 返回订单摘要或明确不可读取 |
| P2-02 | 查询本人物流 | 返回真实状态和轨迹，不生成虚构轨迹 |
| P2-03 | 查询售后资格 | 返回规则依据或资料不足 |
| P2-04 | 订单与物流多目标 | 保留两个目标，分别返回结果或失败原因 |
| P2-05 | 缺订单号 | 进入 waiting_input，补充后续接原任务 |
| P2-06 | 访问他人订单 | 拒绝且不泄露敏感记录是否存在 |
| P2-07 | 断线任务 | 按事件序号续读，不重复执行 |
| P2-08 | 取消任务 | 进入取消终态，快照与事件一致 |
| P2-09 | 授权问数 | 只读查询并保存范围和结果摘要 |
| P2-10 | 写 SQL 或不支持时间条件 | 明确拒绝并说明边界 |

### 4.2 统一处理链路

目标识别 → owner 核验 → 多目标拆分 → 参数检查 → waiting_input 或只读执行 → 事件/SSE → 最终快照 → completed/waiting_input/failed/cancelled

任务回读至少包含 run_id、owner_id、session_id、目标列表、event_sequence、状态、结果快照、错误码和下一步动作。

### 4.3 实施批次

- P2-A 范围模型：固定订单、物流、售后、问数目标结构，每次读取重新核验 owner。
- P2-B 等待输入：保存 interaction id 和版本，补充后续接原 run，过期版本拒绝静默续接。
- P2-C 任务/SSE：事件带序号，断线续读，无法续读时回读最终快照，取消保持幂等。
- P2-D 问数边界：仅允许已支持指标、维度、时间范围，拒绝 INSERT、UPDATE、DELETE、DDL 和多语句。
- P2-E 前端回读：分别展示订单、物流、售后结果，失败提供下一步，刷新后保持同一快照。

### 4.4 P2 通过标准

- 全部能力只读，多目标不丢失。
- 缺订单号可等待输入并续接。
- 越权访问被拒绝且不泄露他人数据。
- SSE 续读不重复执行。
- 取消、失败和资料不足均可回读。
- 写 SQL 和不支持时间条件明确拒绝。
- 结论来自真实数据，缺失时明确说明资料不足。

### 4.5 P2 不做项

不退款、不改址、不支付、不修改订单、不向真实客服外发消息、不伪造物流轨迹、不用管理员身份替代普通用户验收、不把问数结果写回商品事实或知识库。

## 5. 执行顺序和人工卡点

1. P0 先做公网只读补验，再做受控缓存失效验证。
2. P1 完成商品手册横幅和 MCP 二次确认页面验收。
3. P2 先完成范围模型和错误码，再实现等待输入、SSE 续读和只读问数。
4. 每批保存脱敏证据，不覆盖历史报告。
5. 未取得新的提交、推送或部署授权前，只修改本地代码和文档。

人工卡点：保持已登录公网会话，确认 ECS 目标 SHA，确认 P1 页面文案，提供 P2 演示客户与订单范围。

状态枚举：planned、implemented_local、verified_local、verified_public、blocked_manual、excluded。

当前状态：P0=公网补验仍有 schema-context、healthz、版本指纹、未知 hash 和缓存失效缺口；P1 主体=verified_local，P1 残余公网横幅与 MCP 二次确认未通过；P1 跨账号隔离=excluded；P2=普通用户只读回读已完成，P2-08 取消任务保留 blocked_manual，跨账号隔离继续 excluded。

## 9. 2026-12-30 P2 只读回读

- 当前浏览器身份为 admin / super_admin，不符合普通用户验收条件。
- 已完成只读订单摘要、物流有记录/无记录、不可读取订单 404、waiting_input 任务、SSE 事件续读、既有取消终态、只读问数和 SQL 写入拒绝的回读。
- Last-Event-ID=0 返回事件序列 1..5，Last-Event-ID=3 返回 4..5，没有观察到重复事件。
- UPDATE SQL 被拒绝为 SQL_NOT_READONLY。历史不支持时间过滤任务保留 SQL_UNSUPPORTED_FILTER 失败状态。
- 以上结果保存于 .deploy/p0-p2/p2-readonly-admin-recheck-20261230.json，不能替代普通用户 P2 通过证据。
## 10. 2026-12-30 P2 普通用户只读复验
- 普通用户 demo_1002 / customer_user 已确认，证据保存于 .deploy/p0-p2/p2-readonly-customer-recheck-20261230.json。
- P2-01 订单摘要、P2-02 有轨迹和无轨迹物流、P2-03 售后资格、P2-04 订单/物流/售后多目标、P2-05 缺订单号交互、P2-06 不可读取订单 404、P2-07 SSE 序号续读、P2-09 只读问数和 P2-10 写 SQL 拒绝均已完成公网回读。
- P2-08 未执行取消操作。当前普通用户没有可安全取消的历史运行，且本轮限定只读验收，因此保留 blocked_manual，需要专用演示运行或明确的取消授权。
- 本轮不覆盖跨账号隔离，保持 excluded，不把单账号 404 结果扩展为跨账号结论。

## 7. 2026-12-30 公网恢复复验

- Cloudflare 隧道 `zhanggui-local-backend` 已恢复 healthy，检测到 4 条活跃连接。
- 公网 `/backend/api/v1/auth/status` 返回 `200 application/json`，说明公网业务入口已到达源站。
- `schema-context`、`healthz` 和未知 API 路径返回 `401 ENTRY_VERIFICATION_REQUIRED`，属于应用入口安全核验拦截，不能计作业务 JSON 已通过。
- ECS 上 API、Worker 和 Origin 容器运行正常，API 与 Worker 使用同一镜像标签。
- ECS 发布提交为 `a679be79e0dfcb2bd872619be8b5605dacc8b140`，本地 `HEAD` 为 `87672895c044d7aa51dd1f0414f364add3cec40c`，当前版本指纹不一致，不能将公网服务标记为当前工作区版本。
- P0/P1 本次复验记录分别保存于 `.deploy/p0-p2/p0-public-recheck-20261230.json` 和 `.deploy/p0-p2/p1-public-recheck-20261230.json`。
- 完成页面安全核验和应用登录后，需要再次读取 schema-context、Worker 版本指纹、未知 hash 路由、商品手册横幅和 MCP 调试区。

## 6. 2026-12-30 补验记录

- 本机 API `/healthz` 返回 `ready`，Worker 心跳文件返回 `idle`，API 与 Worker 的 `source_sha` 均为 `87672895c044d7aa51dd1f0414f364add3cec40c-dirty`，镜像标签均为 `local-p0`。
- 未登录公网请求被 Cloudflare Access 登录页拦截。HTTP 200 的登录 HTML 不计入健康、schema-context 或版本指纹通过证据。
- 商品手册入口已将 SKU、品牌和完整型号写入当前会话，工作台横幅从会话上下文显示“正在咨询”。
- MCP 在线试调已增加调用前确认卡，展示服务、工具、只读属性、外部来源、脱敏参数字段和审计说明。只有确认且工具明确只读时才调用。
- 前端 `npm run build` 已完成，`vue-tsc` 和 Vite 构建均返回成功。
- 公网登录会话、ECS 镜像指纹、真实公网 schema JSON、Worker 公网状态和页面级人工回读仍待在 Access 已登录浏览器中复验。

## 8. 2026-12-30 已登录公网复验

- 已使用真实 admin 会话回读 auth/me、目录、能力和 MCP 状态。已知业务接口均返回 200 application/json，说明应用登录和业务回源可用。
- schema-context、/backend/healthz、/backend/api/v1/healthz 和 /healthz 均返回 404 application/json，错误码为 PUBLIC_GATEWAY_REJECTED。当前公网 Worker 仍未放行 schema-context 与健康路径，不能将本次结果标记为 P0 通过。
- 未知 API 路径返回 404 application/json，未知 hash #/this-route-does-not-exist 仍保留工作台内容，未显示页面不存在状态。前者满足未知 API 拒绝，后者暴露已部署前端的 SPA 未知 hash 回退缺口。
- 公网运行版本仍与当前工作区不一致。公网清单提交为 a679be79e0dfcb2bd872619be8b5605dacc8b140，镜像修订为 7a5493bf09e786d923ed368e061be02eccc8d41f，当前本地 HEAD 为 87672895c044d7aa51dd1f0414f364add3cec40c。
- 商品详情的“咨询此型号手册”能够打开伴随咨询面板，并显示“下次提问范围：迪卡侬 10mm NBR”。当前公网没有回到工作台显示本地实现的“正在咨询：品牌 完整型号”横幅，因此 P1 手册横幅只记为部分通过。
- MCP 页面能够读取状态和 16 个工具，在线调试面板可见，但执行按钮直接存在，没有本地实现的调用前二次确认卡。本轮未执行外部工具调用，P1 MCP 二次确认记为未通过公网验收。
- 详细脱敏回读保存于 .deploy/p0-p2/p0-p1-public-recheck-20261230-authenticated.json。本次没有提交、推送、部署、跨账号验收或调用外部 MCP。

