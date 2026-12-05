# 本机容器前置 OCR

OCR 属于离线文档解析，不在聊天请求、API 启动或服务器数据服务中执行。服务已纳入 `docker-compose.local.yml`，GPU 优先、CPU 兜底，沿用本机已有 PP-OCRv6 small 模型缓存。Linux 容器不能复用 Windows `.venv-ocr` 的二进制依赖，因此独立构建 Paddle 3.2.0 / PaddleX 3.7.2 镜像；GPU 版使用官方 CUDA 12.6 wheel 的运行库，CPU 版不安装 CUDA，不复制发票业务代码。

## 数据流

`本机 PDF → 断网预检与批准清单 → 本机解析/按需 OCR → 带原页码文本 → 切片 → embedding → 服务器知识和索引 → 发布`

正常文本页仍用 pypdf。低文字且有图像的页面，以及已获准进入解析但文字提取失败的页面，逐页用 pypdf 封装为单页 PDF，通过 PaddleX `POST /ocr` 的 `fileType=0` 发送给本机服务。原始整份 PDF 不上传到服务器。识别结果仅使用返回的文字、分数及坐标；禁用识别可视化和预处理模型，不生成图片摘要。

默认顺序识别，每份最多 100 个 OCR 页面；每页最长 60 秒，不自动重试。单页 PDF 上限 25MiB、返回体上限 4MiB，按 2 倍渲染尺度控制页面至 1600 万像素。每页返回必须恰好一组文字，数组长度、坐标及分数均需有效；任一非空行分数低于 0.5 或整页识别为空则拒绝该文档。分数不是准确率，也不能替代人工核对型号、参数和表格顺序。

任何 OCR 失败都会沿现有批次失败路径写入本机暂停标记，阻止嵌入与发布。取消解析后不再开始下一页识别；正在等待的单页网络请求最多等待本页超时结束。OCR 版本、配置和质量阈值进入解析版本指纹，既有文本版本和已发布知识不覆盖。完整解析成功后复用现有带哈希的 `parsed.json` 缓存；不为失败页面自动反复调用。

## 配置

根 `.env` 与 `deploy/local.env.example` 使用：

```dotenv
KNOWLEDGE_OCR_ENABLED=true
KNOWLEDGE_OCR_DEVICE=auto
KNOWLEDGE_OCR_BASE_URL=http://ocr:8080
KNOWLEDGE_OCR_MODEL_VERSION=PP-OCRv6_small_det+PP-OCRv6_small_rec
KNOWLEDGE_OCR_TIMEOUT_SECONDS=60
KNOWLEDGE_OCR_MAX_PAGES=100
KNOWLEDGE_OCR_MIN_SCORE=0.5
KNOWLEDGE_OCR_MODEL_HOST_DIR=G:/work/ai/.data/paddlex-cache/official_models
KNOWLEDGE_INGEST_ENABLED=false
```

`KNOWLEDGE_OCR_MODEL_HOST_DIR` 是已存在的模型缓存目录，只读挂载到 OCR 容器 `/models`。配置直接指向其中的 `PP-OCRv6_small_det` 和 `PP-OCRv6_small_rec`，不存在时启动失败，不联网补下载。应用镜像不安装 Paddle。OCR 容器限制为 2 核、256 个进程/线程，GPU 版主机内存限额 3GiB、CPU 版 2GiB，临时文件使用 256MiB tmpfs，不建立第二份模型卷。主机内存限额不是显存硬上限。

应用容器通过专用 Docker 网络 `ocr-private` 访问 `http://ocr:8080`。该网络设为 internal，OCR 不挂载项目 `.env`，不接入数据库网络、不映射宿主端口，避免 Windows 8277/18277 端口绑定问题，也不影响其他项目。客户端只允许固定 OCR 服务名或本机地址，不使用系统 HTTP 代理、不跟随重定向，不配置云端 OCR。业务 Python 如直接在宿主启动，无法使用容器私有服务名，应选择本机 Compose 入库入口。

## 手动启停与批次入口

```powershell
./scripts/start-platform.ps1 -Ingest
docker compose --env-file .env -f docker-compose.local.yml --profile ingest ps
docker compose --env-file .env -f docker-compose.local.yml --profile ingest stop knowledge-ingest ocr
```

`start-platform.ps1 -Ingest` 内部调用 `ensure-knowledge-ocr.ps1` 选择设备、准备缺失镜像并等待健康，再启动入库服务。`KNOWLEDGE_OCR_DEVICE=auto` 先检查 Docker GPU，GPU 不可用则使用 CPU；GPU 构建或启动未就绪也只回退一次 CPU，日志保存在忽略目录 `.deploy/knowledge-ocr/`。CPU 也失败则停止，不继续入库。依赖安装保留 Docker 构建缓存，只有显式 `-Build` 或镜像缺失时构建。健康检查只读取 `/openapi.json`，不发送识别请求，不在 Windows 另起服务进程。

可配置 `KNOWLEDGE_OCR_DEVICE=gpu` 强制 GPU、不回退，或 `cpu` 强制 CPU；命令行 `-OcrGpu` / `-OcrCpu` 优先于环境配置。每次启动只选择一个后端，不常驻 GPU/CPU 两份服务，也不在后台反复探测或切换。文件处理期间的 OCR 失败仍暂停整个批次，不静默改用 CPU 重跑原件；排障后可显式用 CPU 启动恢复。

`start-platform.ps1 -Ingest` 统一管理 OCR 和入库容器；普通平台启动不拉起 OCR。两者均为 `restart: "no"`，Docker/系统重启不会自动拉起，需主动执行 Compose。停止整个本机项目时使用 `docker compose --env-file .env -f docker-compose.local.yml --profile ingest --profile ops stop`，包含 OCR，不删除卷。旧版单机 Compose 不启动 OCR，其入库服务显式关闭 OCR；当前 OCR 入口仅为本机分离 Compose。

直接执行本机 Compose 默认选择 GPU；CPU 覆盖文件为 `docker-compose.ocr-cpu.yml`，会清空 GPU 设备申请。纯 Compose 不包含自动回退逻辑，自动选择由统一启动脚本负责。此前掌柜启动的 18277 宿主进程已停止，没有修改发票项目的服务配置。

代码更新后先重新构建后端镜像，再离线生成小批次清单：

```powershell
docker compose --env-file .env -f docker-compose.local.yml build api
./scripts/prepare-knowledge-batch.ps1 -Limit 1
```

OCR 启用时预检会给需要识别的文档记录 `requires_ocr=true`，`chunks/characters` 为 null，不能将其理解为识别或质量检查成功。选择按页数、已知切片数和路径排序，不推算 OCR 字数或耗时。预检容器仍为断网模式，不触发 OCR 或 embedding。

确认批准范围并明确要入库后，才启用 `KNOWLEDGE_INGEST_ENABLED=true` 并执行 `start-platform.ps1 -Ingest`。修改 OCR 开关后重新生成清单；新清单的开关必须与运行配置一致。历史 `needs_ocr` 记录不会被全表重置，新解析器会为批准文档建立新版本。

普通启动不执行 PDF 识别、批量扫描、入库、模型评分或索引重建。服务就绪和真实 OCR 质量验收是两件事，实际处理须显式批准文档范围。

## GPU 优先与 CPU 兜底

已通过现有镜像执行容器内 `nvidia-smi`，Docker 能访问 RTX 4050 Laptop GPU（约 6GiB 显存）。这证明 GPU 设备通路可用，不代表 Paddle GPU 推理已验收。

`docker-compose.local.yml` 默认使用 GPU，`docker-compose.ocr-gpu.yml` 保留为兼容别名。GPU 镜像复用 CPU 镜像的系统依赖、PaddleX 和配置，卸载 CPU Paddle 后按 [PaddlePaddle 3.2 官方 Linux 安装说明](https://www.paddlepaddle.org.cn/documentation/docs/zh/3.2/install/pip/linux-pip.html) 安装 CUDA 12.6 版 `paddlepaddle-gpu==3.2.0`。GPU wheel 自带所需运行库，无须另外安装完整 CUDA Toolkit，但首次仍需下载 Linux 运行库；Windows 的 `.venv-ocr` 二进制依赖无法直接复用。模型目录继续只读共享，不重新下载。

首次先完成 CPU 基础镜像构建，再显式构建 GPU 镜像：

```powershell
docker compose --env-file .env -f docker-compose.local.yml -f docker-compose.ocr-cpu.yml --profile ocr build ocr
docker compose --env-file .env -f docker-compose.local.yml --profile ocr build ocr
```

后续统一启动，默认自动选择 GPU 优先：

```powershell
./scripts/start-platform.ps1 -Ingest
```

强制使用 CPU 时执行 `./scripts/start-platform.ps1 -Ingest -OcrCpu`。GPU 版保持私有网络、无宿主端口、`restart: "no"` 和健康依赖，使用 `gpu:0`；显存与其他 GPU 应用共享。CPU/GPU 的取舍只改变 OCR 执行设备，不改变批准清单、切片和发布逻辑。

## 2026-12-05 初次 CPU 安装记录（历史）

- CPU 镜像已构建，`zhanggui-offline-ocr-1` 已启动并显示 healthy，成功从 `/models` 加载两份既有模型。
- 从临时应用容器读取配置后访问 `http://ocr:8080/openapi.json` 返回 200，确认私有网络连通和 `/ocr` POST 契约；未执行入库入口。
- 实际容器重启策略为 no，8080 仅在容器内部，没有宿主端口映射。一次空闲观测为约 252MiB、CPU 0.15%，不是识别峰值或吞吐测量。
- GPU 仅完成设备通路与 Compose 配置检查；GPU 镜像尚未构建、推理质量尚未验收。
- `KNOWLEDGE_INGEST_ENABLED=false` 保持不变，没有发送 PDF、执行 OCR/embedding、导入文档或修改服务器数据。
- 构建时针对网络慢使用了单次代理和 PyPI 镜像参数，未修改全局代理；Paddle CPU wheel 使用官方安装源。Windows OCR 宿主进程已停止，不再与容器重复运行。

## 2026-12-05 GPU 优先切换结果

- `KNOWLEDGE_OCR_DEVICE=auto` 已写入本机根 `.env` 和模板。统一启动流程实际探测并选择了 GPU，`zhanggui-offline-ocr-1` 已切换为 `zhanggui-ocr:gpu`，状态 healthy。
- 容器内确认 Paddle 3.2.0、CUDA 编译支持为 true、CUDA 12.6，显存分配策略为 auto_growth。没有执行图片/PDF 推理，因此不将就绪检查称为 OCR 质量或性能验收。
- 使用当前应用镜像和入库服务网络读取 `/openapi.json` 返回 200，确认 `/ocr` POST 契约。设备策略为 auto，实际入库开关仍为 false。
- GPU 与 CPU 覆盖配置均解析成功：GPU 申请 GPU 设备，CPU 覆盖清空设备申请；两者都为 restart=no。GPU 故障回退没有做故障注入测试，不能声称该分支已运行验收。
- GPU 镜像及 CUDA/cuDNN 运行库安装完成，`pip check` 无依赖冲突，CPU 镜像保留用于兜底。没有另外安装 Windows CUDA Toolkit，也没有重复下载模型权重。
- 修复了构建 HOME 与 pip 缓存挂载不一致的问题，明确设置 `PIP_CACHE_DIR=/root/.cache/pip`。已下载 GPU 包先转入持久构建缓存，后续日志确认 Using cached；运行库使用官方固定版本安装源。
- 本次没有启动入库主入口，没有导入、向量化或重新发布文档，也未提交、推送代码。

## 2026-12-05 真实 PDF 与单份入库记录

- Docker 数据虚拟磁盘位于本机 F 盘；GPU 镜像复用已有 Linux CUDA 依赖和本机只读模型缓存。
- 对《华为擎云 W525 用户指南》的原 PDF 第 1 页，通过 `fileType=0` 调用 GPU OCR。识别为“用户指南 / HUAWEI”，两行分数分别约 0.99991、0.99981，通过现有 0.5 质量阈值。该文档正文已有可用文本层，正式入库优先使用 pypdf，并非全部 20 页均经过 OCR。
- 单份批准清单只包含 W525；首次尝试即发布，20 页、88 个切片，embedded/indexed 均为 88，无错误。真实 BGE-M3 请求成功，Milvus Strong 查询读回 88 条，MySQL 发布指针一致。
- 此前尝试《华为显示器 B3-271Q 用户指南》时，第 4 页接口示意图被 OCR 识别为低分文字，触发 `OCR_TEXT_UNRELIABLE`，批次立即退出且写入暂停标记，未向量化或发布该文档。提高检测分辨率仍未通过，已恢复原配置；未降低阈值或丢弃低分行来放行。
- B3 失败版本保留，需后续人工核对图示；暂停标记与批准清单已在本机归档，随后单独批准 W525，不会自动重试 B3 或其他历史文档。
- 入库完成后主动停止 Worker，根 `.env` 的入库开关保持 false。PDF 原件和阶段缓存留在本机卷，服务器只接收知识元数据、切片与向量。
- 上述证据仅覆盖单页 PDF OCR、单份文本型文档发布及实际质量失败暂停，不代表复杂图示、全扫描手册、多文档吞吐或 GPU 故障回退均已验收。
