# 本机应用镜像保留策略

前端只发布 Vercel 时，直接上传前端源码，不构建本机 Docker 镜像。仅需更新本机预览时才构建 `zhanggui-frontend:local`。

后端 API 和 Worker 共用 `zhanggui-backend:local`；增量构建使用固定 `zhanggui-backend:dependency-base`，不再按每次镜像 ID 新建 `public-base-*` 标签。显式依赖重建继续使用原构建流程。

`Start-PublicAccess.ps1 -Build` 成功记录镜像后，精确清理前后端仓库中未引用的旧标签。保留 local、dependency-base 和全部运行中或已停止容器引用的镜像；不删除容器、卷、OCR、其他项目或 BuildKit 缓存。

手动盘点：`./scripts/clean-application-images.ps1`。执行清理：`./scripts/clean-application-images.ps1 -Apply`。

验收临时镜像使用固定 `d4-candidate` 标签，验收容器移除后可运行上述清理。不要每次按提交号新建长期保留标签。自动化的临时构建脚本也应遵循此策略。

镜像共享底层数据，镜像列表的大小不能直接相加作为实际占用。此脚本不全局清理无标签镜像或缓存，避免影响其他项目和 GPU 依赖；删除旧标签也不保证立即回收同等磁盘空间。
