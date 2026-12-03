# 本机与云端联合验收

2026-12-03 实际执行结果见 `acceptance-20261203.md`，包含通过项与仍需处理的索引语义问题。

只在本项目运行：服务器提供 MySQL、Milvus、ES 及依赖，本机提供前端、API、业务 Worker 和 SSH 正向隧道。不恢复公网转发，不处理 PDF，不执行索引重建，不操作其他项目。

## 前置条件

- 使用现有 `backend/.venv` Python 3.12 环境，包含 httpx、SQLAlchemy、pymilvus 和 pytest；本脚本不自动安装依赖或 GPU 模块。
- 根 `.env`、专用 SSH 密钥与已核对的 known_hosts 按 `local.env.example` 配置。配置值不会输出。
- 当前 ECS 的 Workbench CLI 已登录且在 PATH 中。云端操作固定针对既有掌柜实例，不创建或购买资源。
- `.deploy/data-migration-20261203/` 中保留了本机迁移报告及压缩索引快照。核验复用其数量与规范化 SHA-256 算法；这些私有数据不提交 Git。缺失时报告阻断，不将空基线判为通过。
- 已有后端与前端 Docker 镜像。源代码变化时先运行 `scripts/start-platform.ps1 -Build` 更新本机镜像。

## 执行

仓库根目录执行，不带开关时只核验现有数据与只读接口，不创建测试会话，不调用模型：

```powershell
.\scripts\verify-platform.ps1
```

完整验收会手动启动本项目云端数据容器及本机四个应用容器，创建并保留测试记录，顺序调用真实模型，并执行 5 并发、30 秒的只读接口检查：

```powershell
.\scripts\verify-platform.ps1 -Start -Smoke -Load -AfterSmoke
```

`-Smoke` 会调用外部嵌入、重排和聊天服务并消耗配额。测试包含问数、知识问答、只读客服、物流、售后资格、写入拦截、幂等和 SSE 断开续读。所有会话、运行、事件与 checkpoint 均保留，不运行会自动清理数据的旧 MySQL 集成测试。

只补验受影响链路，避免无必要的模型调用：

```powershell
.\scripts\verify-platform.ps1 -Smoke -AfterSmoke -Cases analytics,postsale
```

轻量并发检查会每 5 秒记录服务器 available 内存；低于 1GiB 时停止继续发请求并标记失败。业务 Worker 保持 1 并发；此检查不证明高并发容量。`-AfterSmoke` 重新核对原始业务与知识数据指纹，测试会话表不在迁移比对范围。

本地回归与前端构建：

```powershell
.\backend\.venv\Scripts\python.exe -m pytest backend/tests --ignore=backend/tests/test_service_mysql_integration.py -q
npm --prefix frontend run build
```

## 报告和退出状态

每轮报告保存于 `.deploy/acceptance/acceptance-<时间戳>-<随机标识>/`，包含 `data.json`、`smoke.json` 与 `report.json`。失败或阻断时返回非零退出码；单个业务用例失败不会阻止其余用例，报告持续落盘。进程级阻断保留已完成数据，不伪造后续步骤成功。

- MySQL 使用精确行数、UTC 会话及规范化内容指纹；同时检查实际 schema、权限和结构。
- Milvus 检查字段、主键、维度、索引、可见行、内容指纹、业务 ID 覆盖和已有向量自检索。
- ES 检查数量、mapping、IK、内容指纹与真实值匹配。
- 迁移一致与检索语义分别判定：原来的坏索引完整迁入仍是语义失败，不能只因数量相同就判为可用。
- 默认知识新集合尚未创建且没有发布文档时，标记 `not_initialized`；不自动建集合，也不将旧切片检索等同于新 PDF 入库完成。

报告不保存凭据、完整业务正文或模型回答。真实回答、订单信息与测试记录仍按原应用逻辑保存在平台库；页面截图只留在本机忽略目录，不提交或外发。浏览器验收是独立步骤，不会因为 API 脚本成功而自动判为页面通过。

云端共享网关保持原策略，其他掌柜容器仍为 `restart=no`；测试结束后保持本项目服务运行。启停命令见 `local-development.md`。
