# 掌柜智元 · 商品问答与选型验收台账

**选题为《基于大语言模型与 RAG 的商品问答与选型系统设计与实现》**。方向为大模型与智能体，类型为应用系统，难度适中偏难。管理员关联商品资料，用户按型号咨询、比较规格并核对依据。Vue 3、FastAPI、MySQL、Milvus、MinIO 与模型 API 分别承担交互、业务、事实存储、向量检索、原件管理与回答生成。

核心问题是同类商品资料混合时，按型号和当前已发布的关联资料筛选能否减少跨型号误答，同时保留有用信息。问数、客服和 MCP 作为扩展独立评价。

## 2026-12-26 交付范围

基于 0be7788 的工作树。以下证据相对本地 .deploy/closure。目录不纳入 Git。核心闭环仍为 blocked。历史队列 40 项保留原报告，未转为新版成绩。

|节点|入口与前提|成功回读或副作用|失败后动作与当前证据|
|---|---|---|---|
|运行依赖|API、执行 Worker、独立 MCP、SSH Tunnel|核对四库、Redis、MinIO、Milvus、ES、源码及运行 OpenAPI|verified 下报告 18 项通过，真实登录阻塞。inventory-current.json 共 127 个 HTTP 操作，24 个 AI 定义不代表执行数|
|登录与角色|应用登录后获取身份|真实会话、账号和权限|无复用会话，需交互登录一次。禁止用 MCP Key 替代|
|商品创建|管理员在目录新建验收商品|幂等键、商品与 SKU ID、版本，写入演示记录|未执行。冲突回读后核对，超时查回执，不盲重发|
|预检与上传|仅取本批后端验收演示 SKU，调用已有上传预检与确认|上传回执、内容摘要、关联目标|未执行。输入变化后重新预检，原件与商品图片分开|
|解析与发布|确认没有无关待处理任务再启用上传 Worker|回读发布修订、分块数、向量数、索引数、商品关联|未执行。失败保留原修订。用 backend-acceptance-ingest.py 逐项检查，不启动全量扫描|
|用户搜索|目录服务按 15 条顺序读取|364 条、364 个不同 ID、25 页|catalog-pages.json 为服务层快照。未通过登录 HTTP 复核。无效图片隐藏，原始数据不改|
|商品咨询|上下文绑定 SKU，取确认的文档与当前发布修订交集|答案、引用、任务 ID|无绑定只展示目录事实。型号不明先澄清。替代与撤回需复核旧引用，实验不覆盖真实变更|
|比较与追问|选同类商品和共有可定位属性|先核对各型号值和来源，再独立评估模型解释|无来源按未知处理。登录后补测追问、补充输入、重复请求和跨用户拒绝|
|任务恢复|按 run_id 查询结果并续读 events|核对最后事件、快照、消息与取消终态|断流从已读事件恢复，禁止重新提交。登录后复验 SSE 与权限|
|出站 MCP|管理员导入、同步、批准只读工具并启用服务|schema.json 两张表各 3 个索引，开关开启，实际配置 0 项|outbound.xml 共 25 项通过，含临时 MySQL、角色夹具、本机 SSE 与 Streamable HTTP。未验证真实第三方或应用登录工作台|
|治理与恢复|仅限演示记录和真实可恢复候选|对账审计、版本、权限、缓存失效|新版尚未全验，无候选时单列排除，不制造恢复数据|

## 版本与运行证据

本机 API、Worker 与独立 MCP 的 Python 源码指纹为 b6604a8c1816ae034f8d9a3fcf57a6787c1533b1903988fd4107484ce10c5e99。源清单另含迁移和资源文件。regression-current.xml 离线回归 900 通过、2 跳过、31 警告，不含 service_mysql_integration。两项隔离数据库用例在 outbound.xml 独立通过。前端类型检查及生产构建通过，未部署。

|本机证据|结果|边界|
|---|---|---|
|surface-final.json|28/28|独立协议、工具权限、资源、模板、过期撤销和审计。并发批次 surface 的阻塞不算通过|
|ai.json|27/33|定位出目录来源记录未归档、图片路径无效、对比候选缺少可定位来源|
|ai-current.json|31/33|本机新版和云端旧版混用。无资料和歧义商品任务失败，云侧日志存在 CATALOG_DATA_INVALID|
|ai-local.json|33/33，20/20 契约|云端 Worker 暂停期间由本机执行。含商品问答、对比、订单数量独立对账、未支持过滤、客服补充、权限隔离和取消。临时 Key 已撤销，业务表快照相同，活动任务 0→0，等待输入 20→20|

云端 zg-worker 已恢复原镜像 zhanggui-backend:ad24284-catalog-overlay。共享队列仍有版本风险。后续先统一 API 与所有消费进程版本，回读容器内指纹，再以同一批次复验真实应用登录、演示商品创建、上传、发布、引用与追问。不要将本机独立成绩写成公网成绩。review.md 含最终两份 MCP 模型回答和配对实验复核表，均待新评分。

## 2026-12-26 收口补充

- 本地后端全量回归为 `900 passed, 2 skipped`，JUnit 证据为 `.deploy/closure/p3-regression-cbc1533.xml`。
- 外接 MCP 已接入真实 Firecrawl 服务 `https://mcp.firecrawl.dev/v2/mcp`，发现 41 个工具，审批 27 个明确只读工具，并通过正式 Registry/Executor 完成 `firecrawl_search` 调用。定向回归为 44 passed、2 skipped。
- Firecrawl 配置采用 `secret_env: FIRECRAWL_API_KEY`。导入接口只接受受控的 `FIRECRAWL_*` 环境变量名，服务端读取后加密保存，不返回明文，也不写入前端、Git 或普通日志。
- `frontend/src/components/mcp/ExternalMcpPanel.vue` 已纳入提交 `cbc1533b`，不再是未纳入提交的前端文件。
- Chrome DevTools 已看到真实管理员页面，但当前公网业务 API 返回 Cloudflare Access `302`，源站直连返回 `401`。这表示 Tunnel 在线而业务会话未被公网 API 接受。管理员商品创建、真实上传发布、普通用户公网咨询与追问因此保持 `blocked`，没有用本地隔离身份替代真实公网证据。
- 不能把本地 900 项回归或隔离数据库成绩表述为公网业务闭环通过。恢复 Cloudflare Access 的有效会话后，应从 P1 的 A01 继续，并复用同一版本重新记录 P1、P2 和 P3 的真实登录证据。

## 外接 MCP 前端交接

所有路径以 /api/v1 为前缀。使用已有登录态，同源写入携带 X-Mcp-Intent 头，值为 mcp-keys.v1。

1. POST /mcp/external/import-json 可提交下列结构示例。域名仅作占位。422 表示批次格式校验失败，整批零写入。201 时分别读取 imported 和 errors，按 stage 区分 create 和 sync。同步失败仅重试该服务同步，禁止覆盖同名配置。

~~~json
{"mcpServers":{"demo":{"url":"https://example.org/mcp","type":"streamable-http","timeout_sec":15}},"auto_sync":true}
~~~

2. GET /mcp/external/servers?offset=0&limit=15 取得 items、total 和各服务 version。POST /mcp/external/servers/{id}/sync 后以 health_status 判断结果。核对工具定义和远端声明，再 PATCH /mcp/external/servers/{id}。使用回读版本替换示例版本。409 刷新核对，403 检查账号和权限。

~~~json
{"expected_version":2,"tools":[{"name":"lookup","enabled":true,"readonly":true}]}
~~~

3. 单独启用服务并 GET /mcp/external/tools 核对授权目录。POST /sessions/{session_id}/runs 的独立 auto 请求示例如下。工具名来自实际发现结果，不能混用商品、附件或客服上下文。按返回 run_id 回读 /runs/{run_id} 和 /runs/{run_id}/events，失败时展示错误，外部文本不进入本站商品事实。撤销后应同时验证目录不可见、执行拒绝和审计记录。

~~~json
{"mode":"auto","query":"查询演示项","idempotency_key":"demo_lookup_001","external_mcp":{"name":"ext__demo__lookup","arguments":{"value":"sample"}}}
~~~

## 论文配对预实验

脚本 scripts/thesis-product-scope.py。scope.jsonl 首行冻结商品、修订、问题和模型，批次 05d9d66de202dc955fa64328b3bdc59b2fae32d246fca50991ec76237426b9f4。实验在目录读取修复前完成，直接调用知识执行器，未改变生产检索权限。限四款路由器当前发布资料。两组用同一检索问题、相同带型号的生成问题和 group/project-ai，交替顺序，每组每题一次。对照组检索四款资料，限定组取目标商品关联子集。未绑定通过实验中留出关联模拟，歧义分支使用现有澄清规则。耗时含检索、生成及回读，不含用户网络。

|场景|未限定结果与秒数|限定结果与秒数|未限定越界片段|限定越界片段|
|---|---|---|---|---|
|AC8 接口|生成 15.411|生成 3.933|5/5|0/5|
|AC10 无线名称|生成 16.941|生成 21.189|2/5|0/5|
|未指明型号复位|生成 9.404|要求澄清 0.435|不计|不计|
|ER2100 留出关联|生成 20.442|无证据 0.421|不计|不计|
|NER214W 实测功耗|生成 5.652|生成 4.261|2/5|0/5|
|AC8 与 AC10 比较|生成 10.997|生成 16.072|5/5|0/5|

有目标且保留绑定的四题，范围外片段从 14/20 降至 0/20。该指标直接受筛选机制影响，无法证明答案正确性。对比题限定组仍缺充分规格，说明还应核对双方属性覆盖。六题仅作预实验，不作显著性或总体提速推断。

复核时逐条标出回答中的事实、对应引用及目标型号。事实正确率分母为可核验事实数，引用支持率分母为有引用的事实数，另报无引用事实数。跨型号误答率分母为有明确目标的题目数，恰当澄清或拒答率分母为预先确定需要澄清或拒答的题数。零分母填不适用。保留失败和无回答数，人工复核前各项留空，不复用旧分数。

## 2026-12-26 公网闭环复验

- Chrome DevTools 页面已确认应用账号 admin，/auth/me 返回 200，角色为 super_admin，目录分页接口返回 200。
- P1 A01 商品创建通过。创建的演示 SKU 为 sku-e22cb78a3a9948f89d143173b636ff44，型号为 THESIS-CLOSURE-20261226，详情接口回读通过。
- P1 A03 初次上传被公网实例拒绝，返回 403 FORBIDDEN。补齐服务器 KNOWLEDGE_UPLOADS_ENABLED、共享上传卷和专用上传 Worker 后，重试已成功并发布，详见后续 P1 证据。
- P2 商品咨询通过。运行 d6c69fa5-40bf-4c10-a4c9-8b3a49af716b 返回 completed，因演示商品没有发布资料而明确返回资料不足，未生成操作步骤。
- P2 商品对比通过。运行 93405057-c7be-4fb9-b80f-24ccbbffa836 返回 completed，对 asus-fa507nu 与 huawei-matebook-b3-410 的已确认规格与待核对项进行了区分。
- P2 连续追问通过。运行 f2a5ca27-63a0-4cb2-a1cd-e3d6ae95ca5c 在同一会话和同一商品上下文中返回 completed。首次不带上下文的追问被 CATALOG_THREAD_CONFLICT 拒绝，补回上下文后正常完成，证明上下文不能静默丢失。
- P3 阶段脚本未携带浏览器会话，不能作为公网身份证据。后续已改用已登录 Chrome DevTools 完成管理员、问数元数据、客服等待输入和任务事件回读，完整客服选单后结果仍待补验。
- 服务器配置已补齐 KNOWLEDGE_UPLOADS_ENABLED=true，并为 API、Worker 和专用 knowledge-upload-worker 建立共享持久卷。此前缺少开关和上传目录是 P1 失败的根因。
- P1 上传重试成功。Job ed97c90279724e4290a5d99becfadec4 返回 accepted，随后进入 published，文档 ID 为 325238aa5406a3f1149268db754d1b32b8d4dbaaeb78d8d6f4f65723637f1c04。
- 发布资料回读通过。修订 ID 为 2fd0d6b51a0f37b1736349631746da2e76b6ee14ff76b17f997ad67cbdeda0b，状态 published，1 个分块、1 个已嵌入分块、1 个已索引分块。商品资料列表返回 1 条已确认资料。
- 发布资料后的模型问答运行 69ff24e5-cffa-419d-82d6-83e177bc3363 最终失败，错误为 KNOWLEDGE_FIRST_TEXT_TIMEOUT。系统没有把资料摘录伪装成模型完成，保留该失败证据。

## 2026-12-26 P3 公网支线复验

- 外接 MCP 定向回归：102 passed, 2 skipped。密钥保护链路保持为受控 secret_env 解析、Fernet 加密落库，接口仅返回配置状态，不返回 Token。
- 通过已登录 Chrome DevTools 真实管理员会话回读 /auth/me 与 /admin/access，身份为 admin/super_admin，权限包含 knowledge.manage、catalog.manage、customers.read、express.read。
- 问数支线只读回读通过，analytics/tables 返回 5 个元数据表，analytics/metrics 返回 5 个指标定义。该证据证明元数据可读，不等同于金额查询或完整模型问数闭环。
- 客服与任务支线完成一条真实公网流程。创建 session fb3df6f4-a468-471e-b405-dd3e69df29e6、case 6102656a-67df-41b2-bb4b-385eb282af33 和 run 3c12ef6e-bcf5-48e5-908a-d01c16f54fed。物流查询进入 waiting_input，返回最近订单选择项，任务与 SSE 事件可回读，随后使用 user_ended 正常关闭 case。
- 该客服样本证明缺少订单选择时会进入补充输入状态。后续续接已返回订单状态和物流轨迹，客服与任务支线的该样例闭环通过。
- 追加真实公网客服续接证据：session 6d5179f3-8617-4d4e-a90a-a2fd2e1726a1、首个 run 8168ab12-fcb5-4e8b-8704-4234cc9bc9ad、续接 run 29ab19b9-99a3-4fdb-8c9c-15b6f863c83c、case 74a9a083-fad1-4ff2-a1ca-3cf2c1a8a2fc。用户提交有效订单选项后，续接任务 completed，返回订单状态“已发货”和物流轨迹，case 状态为 answered。
- 普通用户专项尝试创建了随机标识的 customer_user 演示账号并立即停用。隔离 Chrome 上下文被 Cloudflare Access 登录页拦截，未导出或伪造 Access Cookie，因此普通用户公网登录、咨询和对比仍保持未验证，不把管理员会话证据冒充普通用户证据。

## 2026-12-26 后续复验收口

- Chrome DevTools 当前可用项目页面回读为 admin/super_admin，/auth/me 返回 200。没有发现可确认的普通用户 Cloudflare Access 会话，因此普通用户商品咨询、对比、引用查看和连续追问仍保持 blocked，不使用管理员会话替代。
- 通过当前管理员页面尝试访问公网 /analytics/sql/explain 与 /analytics/sql/preview，三次请求均返回 PUBLIC_GATEWAY_REJECTED/404。该结果定位为公网路由白名单未开放这些管理接口，不能解释为问数业务逻辑通过或失败。阶段 D 已有的 6/6 后端问数证据继续保留为既有版本证据，当前公网路由复验标记 blocked。
- P1 商品创建、资料上传、解析、向量化、索引、发布和商品关联已在真实公网管理员会话闭环完成。P2 的商品无资料边界、商品对比和上下文连续追问已完成，发布资料后的模型问答仍以 KNOWLEDGE_FIRST_TEXT_TIMEOUT 失败收口，未重复调用模型制造通过结果。
- P3 的管理员权限、客服 waiting_input/续接、任务事件回读和问数元数据回读已有真实证据。普通用户身份隔离、完整公网问数结果对账及发布资料后的模型回答仍未完成。
- 外接 Firecrawl MCP 已接入并完成只读工具审批和调用。凭据只以受控环境变量引用和 Fernet 加密形式保存，接口仅返回配置状态。frontend/src/components/mcp/ExternalMcpPanel.vue 已包含在提交 cbc1533b，当前未发现该文件处于未纳入提交状态。
- 发现公网问数 404 的直接原因是 scripts/public-access/routes.mjs 缺少 POST /analytics/sql/explain 与 /analytics/sql/preview 白名单。已补齐并验证本地 classifyRequest 能正确映射两个接口。
- 已按现有绑定运行公网配置和 Worker 发布流程，部署记录为 dpl_3X85oEHgpAtkTuDYKtFcVHJKB6vB，当前仍处于未就绪状态。公网页面回读暂时仍返回 404，因此未把问数公网验收标为通过。
- 将公网问数白名单从分组表达式拆成两个独立精确条目，并重新配置、停止和启动本项目公网入口。/analytics/sql/explain 与 /analytics/sql/preview 仍返回 404，已排除正则分组表达式和 Origin 未重载源码，阻塞定位为 Worker 到 Origin 的 POST 转发边界。
- 本次仅发布 Worker 路由配置后，`/analytics/sql/preview` 已真实返回 200，`SELECT COUNT(*) FROM fact_order` 返回 295 行计数结果。`/analytics/sql/explain` 对 `SELECT 1` 和同一计数 SQL 仍返回空白 404，不能把完整问数支线标记为通过，继续保留为接口级阻塞。
- 随后重启本机 Origin/Tunnel 并重新加载当前路由后，`/analytics/sql/explain` 与 `/analytics/sql/preview` 均真实返回 200。`EXPLAIN` 返回 `ok=true`，只读预览返回订单数 295。写 SQL 请求被网关拒绝，前后只读计数保持 295，未发生数据写入。公网问数路由阻塞已解除。
- 在首字等待阈值调整为允许上限 60 秒并重启 API/Worker 后，使用已发布演示商品重新发起知识问答。运行 ID 为 11db7723-aaf6-4690-aaac-d3b567ec2bd4，最终仍以 KNOWLEDGE_FIRST_TEXT_TIMEOUT 失败。该结果表明当前模型服务首字响应仍未在 60 秒内返回，不能把资料发布闭环扩展为模型回答通过。

## 2026-12-26 普通用户真实会话复验

- 通过已登录公网页面创建临时 `customer_user` 演示账号，完成初始密码修改并重新登录。账号使用明确的验收标识，验收后已停用。未导出 Cookie、Access Header 或密码。
- 普通用户目录分页返回 200，商品对比接口返回 200，确认普通用户可读取目录事实和同类商品的确定性规格差异。
- 在普通用户身份下创建商品咨询会话并绑定 `asus-fa507nu`，运行 `e98f8a76-e172-43e7-95c1-a4fcb3ee1af3` 完成。回答携带当前商品目录块、资料引用、`documentId` 和当前 `revisionId`，未越出绑定型号。
- 同一会话继续追问，运行 `132c7c52-0fa1-43cc-a7b2-3e6f8f750d6d` 完成，引用仍指向同一商品资料。两次模型首字均未在运行阈值内返回，结果类型为 `extractive_fallback`，正文明确标注为资料摘录，不能作为模型生成通过。
- 因而 P2 的普通用户身份、目录、对比、引用和连续追问链路已取得真实证据，模型生成质量仍按超时负面样本保留。
