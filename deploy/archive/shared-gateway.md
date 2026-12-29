# 共享网关常驻与公网访问前提

2026-12-03 已通过云助手在当前河源 ECS 上实际应用并回读：

- `zg-gateway` 运行中，重启策略为 `always`。
- Docker 服务为 `enabled`，服务器开机后启动 Docker，再按容器策略恢复网关。
- 修改策略前后 `StartedAt` 相同，没有为本次变更重启网关。
- 原网关 Compose 和 `/opt/invoice-intelligence-storage/gateway-restart.override.yml` 的 gateway 策略均同步为 always，旧覆盖文件不会在重建时恢复成 unless-stopped。
- 网关属于 `shared-gateway` profile。普通数据服务配置列表仅含 MySQL、etcd、MinIO、Milvus、ES，不包含共享网关。
- 没有修改 Caddy 的三个站点、证书或其他项目业务容器的策略；没有重启服务器做开机验收。

Docker 的 always 策略处理异常退出、Docker 重启和服务器开机；它不是阻止管理员主动停止容器的锁。若手工停止了共享网关，应单独恢复：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml --profile shared-gateway up -d gateway
```

停止掌柜自己的数据服务，保留共享网关和其他项目：

```bash
sudo docker compose --env-file /opt/zhanggui/.env -f /opt/zhanggui/docker-compose.server.yml stop mysql etcd minio milvus elasticsearch
```

本次检查发现业务服务原先已停止，前端首页为 200、API 健康为 502；恢复现有掌柜数据服务和本机 API/Worker/隧道后，公网健康为 200/ready，表定义接口为 200/5 条。没有开启文档自动入库、创建模型问答任务或购买新云主机。

## 备案与可用性

当前公网 API 网关位于阿里云中国内地河源地域。[阿里云官方规则](https://help.aliyun.com/zh/icp-filing/not-for-the-record-dns-can-access-to-different-areas)明确：未备案域名直接解析到阿里云中国内地服务器，会被监测并阻断访问。其[服务器备案说明](https://help.aliyun.com/zh/icp-filing/basic-icp-service/user-guide/icp-filing-server-access-information-check)同样要求使用中国内地服务器时在接入商完成适用备案。

静态前端放在 Vercel，不会自动消除中国内地 API 源站的备案要求。固定域名和 TLS 解决地址及加密问题，也不能替代备案。当前某次 HTTP 200 只证明该次请求成功，不等于所有访客、所有时间和所有业务操作已经通过验收。

因此应选择完成适用备案，或把公网 HTTPS 网关迁往中国香港等非中国内地地域并核对适用要求。现有河源服务器可以保留私有数据库及检索服务，通过受限连接访问，不需要把全部项目迁走。迁移入口需要另行确认实际费用和影响范围，本次没有购买资源或改动三个项目的解析记录。

访问失败应区分备案阻断、认证拒绝、服务停止、隧道中断及网络波动；没有拦截页面或对应证据时，不将具体每次超时都归因于备案。即使网关常驻，业务数据库、本机服务、SSH 通道和访问凭据仍须就绪。
