# DeepAgents API 接口说明

本文档基于当前服务实现，逐一说明 [src/api/server.py](src/api/server.py) 中每个接口的用途与逻辑。

## 全局初始化逻辑

- 应用实例：使用 FastAPI 构建 API 服务。
- 目录准备：
  - `output/`：对外提供生成内容的下载和列表查询。
  - `updated/`：保存上传文件，按会话分目录存储。
- CORS：全部开放，允许任意来源访问。
- WebSocket 管理器：在应用启动时绑定当前事件循环，确保跨线程/协程安全投递。

## 1) 启动事件

**事件**：`@app.on_event("startup")`

**作用**：
- 获取当前事件循环并绑定给 WebSocket 管理器。
- 使后台任务（如 Agent 运行）可以安全地向 WebSocket 推送消息。

**核心步骤**：
1. `asyncio.get_running_loop()` 获取当前事件循环。
2. `manager.set_loop(loop)` 绑定事件循环。

## 2) 创建任务

**接口**：`POST /api/task`

**请求体**：
```json
{
  "query": "用户请求内容",
  "thread_id": "可选，已有会话ID"
}
```

**返回**：
```json
{
  "status": "started",
  "thread_id": "实际会话ID"
}
```

**逻辑说明**：
1. 若未提供 `thread_id`，则自动生成新的 UUID 作为会话 ID。
2. 使用 `asyncio.create_task` 异步启动 `run_deep_agent(query, thread_id)`，避免阻塞主线程。
3. 立即返回 `thread_id`，前端可用该 ID 订阅 WebSocket 或继续发起交互。

**注意点**：
- Agent 实际执行时通过 WebSocket 实时推送进度与结果。

## 3) 上传文件

**接口**：`POST /api/upload`

**请求**：
- `multipart/form-data`
- 字段：
  - `files`: 一个或多个文件
  - `thread_id`: 会话 ID

**返回**：
```json
{
  "status": "uploaded",
  "files": ["a.pdf", "b.txt"]
}
```

**逻辑说明**：
1. 根据 `thread_id` 创建目录：`updated/session_{thread_id}`。
2. 逐个保存上传的文件（二进制写入，支持任意格式）。
3. 返回保存成功的文件名列表。

**注意点**：
- 使用 `shutil.copyfileobj` 高效拷贝流，避免大文件一次性读入内存。

## 4) 下载文件

**接口**：`GET /api/download?path=...`

**参数**：
- `path`: 文件的绝对路径（通常由文件列表接口获得）

**返回**：
- 文件流（触发浏览器下载）

**逻辑说明**：
1. 将 `path` 解析为绝对路径。
2. 校验该路径必须在 `output/` 目录下，避免越权访问。
3. 检查文件是否存在。
4. 使用 `FileResponse` 返回文件。

**错误返回**：
- `{"error": "拒绝访问: 只能下载输出目录下的文件"}`
- `{"error": "无效的路径参数"}`
- `{"error": "文件不存在"}`

## 5) 列出文件

**接口**：`GET /api/files?path=...`

**参数**：
- `path`: 目标目录的绝对路径（必须在 `output/` 目录下）

**返回**：
```json
{
  "files": [
    {
      "name": "result.txt",
      "type": "file",
      "path": "绝对路径",
      "size": 1234,
      "mtime": 1710000000.0
    }
  ]
}
```

**逻辑说明**：
1. 解析并校验路径，必须在 `output/` 目录下。
2. 若目录不存在，返回错误。
3. 递归遍历目录（`rglob("*")`），收集所有文件元数据。
4. 按 `mtime` 倒序排序，最新文件优先。

**错误返回**：
- `{"error": "拒绝访问: 只能访问输出目录下的文件"}`
- `{"error": "目录不存在"}`
- `{"error": "路径无效: ..."}`

## 6) WebSocket 实时通信

**接口**：`GET ws://<host>/ws/{thread_id}`

**作用**：
- 与前端建立长连接，实现实时推送。
- 以 `thread_id` 作为会话隔离的关键标识。

**逻辑说明**：
1. 通过 `manager.connect(websocket, thread_id)` 注册连接。
2. 进入循环，持续接收前端消息（通常是心跳 ping）。
3. 每次收到消息后，返回 `pong` JSON。
4. 断开或异常时，从连接管理器中清理。

**返回示例**：
```json
{
  "type": "pong",
  "message": "服务端已收到: ping"
}
```

## 7) 本地运行入口

**入口**：
```python
if __name__ == "__main__":
    uvicorn.run("api.server:app", host="0.0.0.0", port=8000, reload=True)
```

**作用**：
- 用 Uvicorn 启动服务，默认监听 `0.0.0.0:8000`，支持热加载。

---

## 与监控/上下文模块的关系

- WebSocket 推送能力依赖 [src/api/monitor.py](src/api/monitor.py) 中的 `ConnectionManager`。
- 任务执行上下文与线程 ID 的隔离依赖 [src/api/context.py](src/api/context.py)。

以上说明保持与当前代码一致，如需补充接口约束或扩展字段，请告知。
