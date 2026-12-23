# AI 选型解析限流记录

## 应用侧

- 匿名调用范围仅为 `POST /api/v1/catalog/requirements/draft`；其他目录路由仍要求现有应用身份。
- 数据库按来源 IP 的 HMAC 哈希计数：每分钟最多 3 次、UTC 自然日最多 10 次；存储不可用时拒绝模型调用。
- API 实例内并发最多 4 个解析请求，单次整体处理最多 25 秒。
- IP 只在可信网关开启的公网模式下读取 `CF-Connecting-IP`；其余情况使用 TCP 对端地址，不信任任意转发头。

## Cloudflare 边缘侧

- 已只读确认 `takagihub.online` Zone 与 `ask.takagihub.online` 主机名。
- 现有 `http_ratelimit` 阶段包含 Bookworm 登录限速规则，Zone 当前限额为该阶段最多 1 条规则。
- 新规则限定到 `POST /api/v1/catalog/requirements/draft` 的 3 次/10 秒请求方案未能创建：Cloudflare 返回 `exceeded the maximum number of rules in the phase http_ratelimit: 2 out of 1`；没有覆盖或修改既有规则。
- 24 小时周期的 dry-run 也被 Cloudflare 拒绝，未写入任何边缘规则。应用数据库限额仍独立生效。

## 当前边界

Cloudflare 边缘突发限速未配置。若要补齐，需要先在 Cloudflare 侧腾出该阶段规则额度，或由维护者设计并授权对既有规则进行安全合并；不得替换 Bookworm 规则来规避额度。
