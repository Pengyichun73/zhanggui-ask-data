# CLI 模块说明

本文档用于说明 smart_customer_ai/cli 目录下各文件职责、命令用途，以及常见调用方式。

## CLI 入口与注册

- 入口模块：smart_customer_ai/cli/__init__.py
- CLI 组：SmartCostomerCLI（Click Group）
- 子命令在 main() 内注册：init、train、run、shell、export、inspect
- 环境变量：启动时会尝试加载当前工作目录下的 .env

## 命令总览

- init：创建新项目骨架（config/domain/endpoints/flows/actions）
- train：训练或验证模型包（data + domain + config）
- run：启动 API 服务与可选的调试页面
- shell：命令行交互式对话
- inspect：启动调试页面服务（可自动打开浏览器）
- export：导出模型或项目配置数据

## 文件与命令说明

### smart_customer_ai/cli/__init__.py

- 定义 Click 组与全局参数：--version、--verbose、--debug
- 自定义帮助信息格式（SmartCostomerCLI）
- 加载 .env 并把当前目录加入 Python Path
- 运行时注册各子命令
- main() 为 CLI 入口

### smart_customer_ai/cli/init.py

- init_command：初始化新项目
- ProjectTemplate：模板类型枚举
- create_project_structure() 生成：
  - config.yml、domain.yml、endpoints.yml
  - data/flows.yml
  - actions/actions.py 与 actions/__init__.py
  - README.md 与 .gitignore
- generate_assistant_id() 生成随机 assistant_id

**实际调用示例**

```bash
smart_customer init
```

```bash
smart_customer init --path ./my_bot
```

```bash
smart_customer init --template basic --no-prompt
```

**常见参数组合**

- 快速创建项目目录：
  ```bash
  smart_customer init -p ./my_bot --no-prompt
  ```
- 指定模板类型：
  ```bash
  smart_customer init -p ./my_bot -t tutorial
  ```

### smart_customer_ai/cli/train.py

- train_command：训练或验证模型
- 自动探测 domain 路径（domain/ 或 domain.yml）
- 使用 Trainer 与 TrainerConfig 执行训练
- --dry-run 仅验证 Domain 与 Flows

**实际调用示例**

```bash
smart_customer train
```

```bash
smart_customer train --data ./data --config ./config.yml --domain ./domain.yml
```

```bash
smart_customer train --dry-run
```

**常见参数组合**

- 仅校验数据与配置：
  ```bash
  smart_customer train --dry-run
  ```
- 自定义输出目录：
  ```bash
  smart_customer train -o ./models
  ```
- 强制重新训练：
  ```bash
  smart_customer train --force
  ```

### smart_customer_ai/cli/run.py

- run_command：启动 FastAPI 服务
- 从项目目录或模型包加载 Agent
- 支持 REST 与 WebSocket 通道
- 支持 CORS、host/port、inspect 等开关

**实际调用示例**

```bash
smart_customer run
```

```bash
smart_customer run --model ./models/latest --port 8080
```

```bash
smart_customer run --enable-inspect --cors http://localhost:3000
```

**常见参数组合**

- 开启调试页面：
  ```bash
  smart_customer run --enable-inspect
  ```
- 只启用 REST 通道：
  ```bash
  smart_customer run --channel rest
  ```
- 配置 CORS 多来源：
  ```bash
  smart_customer run --cors http://localhost:3000 --cors https://example.com
  ```

### smart_customer_ai/cli/shell.py

- InteractiveShell：命令行交互对话
- 支持 /help、/reset、/slots、/history、/debug、/quit
- shell_command 加载模型并启动异步会话

**实际调用示例**

```bash
smart_customer shell
```

```bash
smart_customer shell --model ./my_project
```

```bash
smart_customer shell --sender-id test_user
```

**常见参数组合**

- 指定模型目录 + 自定义 sender_id：
  ```bash
  smart_customer shell -m ./my_project --sender-id demo_user
  ```

### smart_customer_ai/cli/inspect.py

- inspect_command：启动调试页面服务
- 加载 Agent 并启用 inspect UI
- 可选择不自动打开浏览器

**实际调用示例**

```bash
smart_customer inspect
```

```bash
smart_customer inspect --model ./my_project --port 5005
```

```bash
smart_customer inspect --no-browser
```

**常见参数组合**

- 自定义 host/port 并允许特定 CORS：
  ```bash
  smart_customer inspect -H 0.0.0.0 -p 8080 --cors http://localhost:3000
  ```

### smart_customer_ai/cli/export.py

- export_command：导出模型或项目
- 支持 tar.gz / zip / dir / json
- JSON 导出使用 Domain.as_dict()
- 目录导出包含 domain/config/endpoints/data/actions
- 压缩导出基于目录导出打包

**实际调用示例**

```bash
smart_customer export --output ./export/model.tar.gz
```

```bash
smart_customer export --format zip --output ./export/model.zip
```

```bash
smart_customer export --format json --output ./export/domain.json
```

**常见参数组合**

- 导出目录结构（包含数据与配置）：
  ```bash
  smart_customer export --format dir --output ./export/project
  ```
- 只导出配置（不包含训练数据）：
  ```bash
  smart_customer export --output ./export/model.tar.gz --no-data
  ```
