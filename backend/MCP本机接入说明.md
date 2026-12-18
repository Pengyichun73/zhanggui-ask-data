# 掌柜智元 MCP 本机接入

## 2026-12-18 当前运行补充

机器公网地址：`https://ask-mcp.takagihub.online/mcp`。仅支持带个人Bearer Key的POST Streamable HTTP JSON请求，不提供网页验证码、OAuth自动登录、GET事件流或任意URL代理。当前官方Python SDK 2.3.0已通过公网tools/list、商品读取及同一Access用户任务状态读取；不代表所有第三方客户端均兼容。

网页管理API及工具服务已部署到现有API/Worker，179个后端文件与当前源码逐项一致。现有网页Worker已发布管理路由与机器子域名分流代码。**Vercel托管连接已恢复，生产前端部署 `dpl_GRNsxRwGBWDgYGNSPTZ2AbXNoXkX` 已READY；访问 `https://ask.takagihub.online/#/mcp` 使用当前控制台。** 23个JS/CSS资源与保存源码在实际生产公开构建变量下的重建摘要一致，默认域名与部署域名的防绕过检查通过。本轮未提交或推送，后续Git部署必须包含当前改动，避免覆盖已发布功能。

公网入口复用既有Named Tunnel及Service Auth凭据，仅新增本项目机器子域名DNS与Worker路由，并在既有受保护Tunnel ingress精确增加 `/mcp`。未新建Tunnel、Service Token或Access应用，未给网页增加Access豁免。域名级DNSSEC仍共享原信任链，没有新增DS。

日常先启动既有业务与公网入口，再执行 `scripts/Start-Mcp.ps1`；关闭机器协议仅执行 `scripts/Stop-Mcp.ps1`。MCP停止时机器请求返回503，已登录网页商品目录仍可读取；不回退其他上游。完整项目停止仍先停MCP再停SSH等依赖，不停止共享ECS。

邀请资格与机器Key分别维护。恢复或撤销网页Access会话不会自动撤销个人Key；移除受邀用户时必须同时撤销其MCP Key。不要向他人分发local-user Key来借用维护者身份。

当前不保留验收Key。本人正式Key应在已发布的管理控制台或受信交互式CLI明确创建；本轮公网临时Key已撤销，不能把报告中的测试记录当作可用客户端凭据。已登录公网控制台已实际完成一次临时Key创建、真实商品读取、敏感显示清理和撤销；该调用台不代表独立协议探测。官方SDK2.3.0的公网协议另有11项有限验收。

当前发布已通过现有Confirm-PublicAccess的18项证据门禁，ready=true。未变更的网页身份、Turnstile、SSE及原基础设施启停项明确沿用同日基线，不声称本轮重新执行；新增MCP机器链路、停止隔离、网页凭据闭环与资源版本单独记录。阶段4仍关闭，ready不代表所有未来能力已实施。

### 本轮发布回滚

私有恢复资料位于 `.deploy/public-access/mcp-release-before.json`、`mcp-runtime-before.env`、`mcp-worker-before.json`、`mcp-machine-preflight.json`、`mcp-machine-route.json`。其中可能包含私有配置，不上传、不打印全文。

1. 先移除本轮新增且ID/目标仍匹配的机器DNS与Worker路由；不删除网页路由或其他项目记录。
2. 核对没有并发配置改动后，将本项目Tunnel ingress恢复到快照；保留Access/AUD和其余路径。
3. 停止独立MCP，恢复本轮前的runtime.env及 `zhanggui-backend:before-mcp-console` 镜像，按现有Compose只重建API/Worker，不动SSH和卷。
4. 如需回滚Worker代码，使用快照中的已部署版本及原绑定；不重新生成Secrets。前端回滚到私有发布记录中的previousDeployment，记录位于 `.deploy/public-access/mcp-frontend-release.json`，历史部署记录在mcp-frontend-history；同时核对回滚后生产alias，不重建旧Git提交冒充回滚。
5. 保留0013表及已撤销凭据审计记录。源码、镜像与前端版本恢复核对完毕前保持ready=false，不用旧验收记录代替当前版本验收。

## 本机准备阶段历史记录

源码提供独立本机 Streamable HTTP 服务、六项只读工具、网页管理API和个人凭据管理。默认禁用。2026-12-18已准备SDK、执行0013迁移，在临时容器回环地址完成24项真实协议检查；临时进程已退出、验收Key全部撤销。公网机器入口未发布，网页控制台启停和协议探测未实现，正式应用镜像尚未更新。

原API继续使用原启动方式。直接Python启动固定绑定 `127.0.0.1:8011`，不启用代理头。Docker方式由专用脚本查询当前项目网络网关，容器内部监听8011，仅发布到宿主机 `127.0.0.1:8011`；只接受回环或该精确网关地址，不信任转发头，不放行整个私网网段。

## Docker日常启停

先按既有流程启动本项目SSH隧道，再在仓库根目录执行：

```powershell
.\scripts\Start-Mcp.ps1 -Build
.\scripts\Start-Mcp.ps1
.\scripts\Stop-Mcp.ps1
```

首次及后端源码变化后使用 `-Build`；日常重复启动复用现有容器，并核对源码摘要、镜像ID及匿名401就绪状态。只操作MCP，不重启API、Worker或SSH，不注册自启动，重启策略为no。完整项目停止命令带 `-LocalDependencies` 时会先停止MCP，再停SSH等依赖。启动记录位于忽略目录 `.deploy/mcp-sdk/`。匿名401仅证明入口认证层就绪，不代表个人Key可读数据库。

2026-12-18已实际从Windows宿主机使用官方客户端读取目录，临时Key随即撤销；重复启动容器ID不变，停止MCP时其他本项目运行容器ID保持不变，随后恢复MCP运行。公网机器协议现已另行发布，见文首当前运行补充。获取个人Key可进入容器的交互终端后执行下文CLI，不能把Key写入Compose或前端变量。

## 准备顺序

1. 在项目既有Python 3.12环境中准备可选依赖 `.[mcp]`，固定 `mcp==2.3.0`。依赖安装不等于协议验收，不需要开发环境Magpie SDK或凭据。
2. 按原备份与显式迁移流程准备 `0013_mcp_api_keys.sql`。不要重建业务数据库、导入样例或执行无关迁移。
3. 核实个人owner：必须与可信网页身份映射一致，不能用邮箱、猜测哈希或其他项目owner替代。本机local-user不能读取Access用户会话。
4. 在交互终端使用下面的可信管理命令；关闭终端转录、录屏及共享。完整Key只显示一次，列表无法取回。
5. 将 `MCP_ENABLED` 显式设置为true，再执行 `python -m zhanggui.mcp.server`。此命令前台运行，Ctrl+C停止，不注册开机启动。
6. 客户端使用启动脚本输出的 Streamable HTTP 地址（默认优先尝试 `http://127.0.0.1:8011/mcp`，若被 Windows 保留端口占用则自动切换到 `18011–18111` 中的可用端口），通过 Authorization Bearer 携带个人 Key。各客户端配置格式需按实际版本核对，不复制含真实Key的配置到Git。

## 凭据命令

在backend目录、已激活的项目Python环境中执行。以下为命令格式，尖括号位置由操作者填写本项目已核实的值，不可原样执行：

```text
python -m zhanggui.mcp.manage --owner <已核实owner> list
python -m zhanggui.mcp.manage --owner <已核实owner> issue --label "个人客户端" --scope catalog.read --days 30
python -m zhanggui.mcp.manage --owner <已核实owner> revoke --id <本人凭据ID>
```

issue要求交互确认ISSUE，禁止管道及重定向。回执丢失先核对列表并撤销无法保存的Key，不盲目重复发放。每owner最多3把有效Key，有效期1至90天。另一可选scope为 `platform.self.read`，多scope使用重复的 `--scope` 参数。

## 网页管理与停用

`MCP_KEY_MANAGEMENT_ENABLED` 默认false；开启后，写操作仍需要 `MCP_MANAGEMENT_ORIGINS` 精确来源白名单和 `X-MCP-Intent: mcp-keys.v1`。空白名单拒绝写入。该配置独立于机器协议进程。

管理API位于原API的 `/api/v1/mcp/*`，不同于独立机器服务的 `/mcp`。共享白名单源码已增加精确管理路径及意图头转发，但尚未发布到Cloudflare；前端源码更新不代表公网已部署。不要泛化开放未知路径。

网页只读调用台位于POST `/api/v1/mcp/call`，需要已认证网页身份、有效同源意图以及X-Mcp-Key中的本人Key。仅复用固定六项工具服务，不是独立协议探测；Key发出即清空输入，不写浏览器存储。控制台与机器协议各自实施单进程并发和频率限制，不是跨进程统一总额度。现有生产页面和API尚未包含此调用台版本。

停止独立MCP进程不会停止业务API、SSH或共享ECS；禁用入口不会撤销Key。回滚可停MCP进程并将两个开关设为false，按需撤销本轮Key；保留新增表，不删除数据卷或回退无关迁移。

## 能力和证据边界

仅开放六项只读工具。本人任务当前仅返回状态元数据，不返回历史回答、错误原文、原件或预签名链接。无模型调用、任务提交、入库或业务写入工具。

单进程每Key每分钟60次、最多4个包含认证中的并发；输入体32KiB、工具参数16KiB、序列化输出256KiB。仅接受POST，禁用GET流与DELETE会话。官方2.3.0客户端本机只读调用已验收，其他客户端版本尚未验证。不得把本机协议通过当作公网部署或全部故障场景通过。
