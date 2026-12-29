# 智能客服系统项目结构与功能说明

本项目是一个基于 LangGraph 和 LLM 的高度模块化智能客服系统。

## 核心目录树

- **smart_customer_ai/** - 项目根包目录
    - `__init__.py` - 初始化包
    - **`__main__.py`** - **程序总入口**，支持 `python -m smart_customer_ai` 启动，负责加载环境变量并调用 CLI。
    - **`agent/`** - **核心 Agent 层**：基于 LangGraph 编排整个对话生命周期。
        - `actions.py` - 定义并注册系统动作（Action），如查询订单、物流等业务逻辑。
        - `agent.py` - Agent 主类，负责加载 Domain、Flows、Policies 并构建图执行器。
        - `message_processor.py` - 消息处理器，封装了从接收消息到返回响应的端到端逻辑。
        - **`graph/`** - **状态图编排**：定义对话流的节点和边。
            - `builder.py` - 构建 LangGraph 状态图模型。
            - `state.py` - 定义图中传递的状态（State）结构。
            - **`nodes/`** - **图节点定义**：
                - `understand.py` - NLU 节点：理解用户意图并生成命令。
                - `guard.py` - 守卫节点：安全过滤或预处理。
                - `policy.py` - 策略节点：决定下一步采取什么动作（Action）。
                - `action.py` - 动作执行节点：调用具体的业务代码或 API。
                - `response.py` - 响应生成节点：将结果转化为用户可见的文本。
    - **`api/`** - **服务层**：提供 Web 访问接口。
        - `server.py` - 基于 FastAPI 或类似的 Web 服务器，提供 RESTful API。
    - **`channels/`** - **通道层**：支持不同终端的接入。
        - `base_channel.py` - 通道抽象基类。
        - `console_channel.py` - 命令行对话通道。
        - `rest_channel.py` - 标准 HTTP 接口通道。
        - `socketio_channel.py` - 基于 Socket.IO 的实时双向通信通道。
    - **`cli/`** - **命令行工具**：管理、训练和运行系统的工具集。
        - `init.py` / `run.py` / `shell.py` - 初始化工程、启动服务、进入交互式 Shell。
        - `train.py` / `export.py` - 模型训练与部署导出工具。
    - **`core/`** - **内核模型**：定义对话系统的基础数据结构。
        - `domain.py` - 定义系统的能力边界（Intent, Slot, Action, Response 的集合）。
        - `slots.py` - 定义槽位（Slot）及其提取/校验逻辑。
        - **`tracker.py`** - **状态追踪器**：记录对话历史、槽位值和当前栈状态。
        - **`stores/`** - **存储实现**：支持内存、JSON 或 MySQL 持久化对话状态。
    - **`dialogue_understanding/`** - **对话理解层（NLU+）**：
        - **`commands/`** - **命令模式**：将 LLM 的输出结构化为具体命令（如 `SetSlot`, `StartFlow`）。
        - **`flow/`** - **流程管理**：支持 YAML 定义的任务型对话流程及其执行引擎。
        - **`generator/`** - **命令生成器**：利用 LLM 和 Prompt 将用户自然语言转为内部命令。
        - **`processor/`** - **命令处理器**：将生成的命令作用于 Tracker 和状态栈。
        - **`stack/`** - **对话栈**：管理流程嵌套、中断与恢复的核心机制（`DialogueStack`）。
    - **`nlg/`** - **自然语言生成**：
        - `template_nlg.py` - 基于模板的文本生成。
        - `response_rephraser.py` - 利用 LLM 对原始响应进行润色或多态化处理。
    - **`policies/`** - **决策策略**：决定系统应对用户说什么或做什么。
        - `flow_policy.py` - 任务流策略：根据当前 Flow 进度决定下一步。
        - `enterprise_search_policy.py` - 知识库/搜索策略：当无法进入流程时进行 RAG 搜索。
        - `policy_ensemble.py` - 策略集成：对多个策略的得分进行仲裁。
    - **`retrieval/`** - **检索层**：
        - `embedder.py` - 向量化模型接口。
        - `flow_retriever.py` - 根据意图检索最匹配的对话流程。
    - **`shared/`** - **公共库**：
        - `config.py` - 全局配置管理。
        - `yaml_loader.py` - 安全加载 YAML 文件的工具。
        - **`llm/`** - **LLM 客户端**：适配 OpenAI, LangChain 等不同的模型供应商。
    - **`training/`** - **训练与优化**：
        - `trainer.py` - 训练流程控制。
        - **`finetune/`** - **微调工具**：生成合成数据、进行意图识别或指令微调的脚本。

## 系统总结
该项目是一个高度模块化的智能客服框架。它结合了**确定性的流程控制（Flow Stack）**和**非确定性的 LLM 生成能力**。通过 LangGraph 的状态图编排，将对话理解、策略决策、动作执行和语言生成紧密串联，能够高效处理从简单的 FAQ 到复杂的业务办理场景。
