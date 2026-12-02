# 策略器调用链文档（面向研发）

本文目标：用分模块流程图 + 文字说明，让研发快速理解“策略器从解析到生成回复”的完整调用链。

## 总览

入口节点：policy_node
- 负责拉起策略集成器预测
- 有 CommandProcessor 的快速分支

策略集成器：PolicyEnsemble
- 按优先级遍历策略，选择置信度最高的预测

具体策略：
- FlowPolicy（流程驱动）
- EnterpriseSearchPolicy（检索/RAG/降级）

相关源码：
- smart_customer_ai/agent/graph/nodes/policy.py
- smart_customer_ai/policies/policy_ensemble.py
- smart_customer_ai/policies/flow_policy.py
- smart_customer_ai/policies/enterprise_search_policy.py
- smart_customer_ai/policies/base_policy.py

## 模块一：策略入口（policy_node）

```mermaid
flowchart TD
    A[policy_node] --> B{action_count == 0 且 process_result 有 next_action?}
    B -- 是 --> C[直接构造 PolicyPrediction
confidence=1.0]
    C --> D[返回 current_prediction]
    B -- 否 --> E[调用 PolicyEnsemble.predict]
    E --> F[得到 prediction]
    F --> G[is_finished判断 action_listen or None]
    G --> D
```

核心说明：
- 如果 CommandProcessor 已给出 next_action 且不是 action_run_flow_*，直接返回（跳过集成器）。
- 否则进入 PolicyEnsemble 预测，拿到 action 与 confidence。

## 模块二：策略集成器（PolicyEnsemble）

```mermaid
flowchart TD
    A[PolicyEnsemble.predict] --> B[按 priority 由高到低遍历策略]
    B --> C{should_predict?}
    C -- 否 --> B
    C -- 是 --> D[policy.predict]
    D --> E{prediction.is_abstain?}
    E -- 是 --> B
    E -- 否 --> F{confidence >= min_confidence?}
    F -- 否 --> B
    F -- 是 --> G[记录 best_prediction]
    G --> H{confidence >= 1.0?}
    H -- 是 --> I[提前返回 best_prediction]
    H -- 否 --> B
    B --> J[遍历结束]
    J --> K{best_prediction?}
    K -- 有 --> L[返回 best_prediction]
    K -- 无 --> M[返回 fallback_action]
```

核心说明：
- 严格按优先级遍历策略；非放弃预测中选最高置信度。
- 置信度达到 1.0 会提前短路返回。
- 全部放弃时返回 fallback_action（默认 action_listen）。

## 模块三：FlowPolicy（流程驱动策略）

```mermaid
flowchart TD
    A[FlowPolicy.predict] --> B{active_flow 是否存在?}
    B -- 否 --> C[abstain]
    B -- 是 --> D{flow_frame.completing?}
    D -- 是 --> E[重置槽位
end_flow
返回 action_flow_completed]
    D -- 否 --> F[循环执行 executor.execute_next_step]
    F --> G{result.slot_to_collect?}
    G -- 是 --> H[写入 flow_frame.slot_to_collect
返回收集 action]
    G -- 否 --> I{result.action?}
    I -- 是 --> J[判断是否最后 action
必要时设置 completing
或推进 step]
    I -- 否 --> K{result.flow_completed?}
    K -- 是 --> L[重置槽位
end_flow
action_flow_completed]
    K -- 否 --> M{result.next_step_id?}
    M -- 是 --> N[推进 step
continue 循环]
    M -- 否 --> O[action_listen]
```

核心说明：
- FlowPolicy 是高优先级策略，只要 active_flow 存在就执行。
- collect 分支会返回“询问动作”，并写入对话栈 slot_to_collect。
- action 分支负责推进 step，并在最后动作时设置 completing。

关键函数：
- predict: 主流程
- _reset_scoped_slots: flow 结束时重置槽位
- _preset_slot_to_collect_if_needed: action 后预设下一步收集槽位

## 模块四：EnterpriseSearchPolicy（检索/RAG/降级）

```mermaid
flowchart TD
    A[EnterpriseSearchPolicy.predict] --> B[读取对话栈 top_frame]
    B --> C{是否刚执行过 action?}
    C -- 是 --> D[abstain]
    C -- 否 --> E{top_frame 类型?}
    E -- Search --> F[_handle_search_frame]
    E -- ChitChat --> G[_handle_chitchat_frame]
    E -- CannotHandle --> H[_handle_cannot_handle_frame]
    E -- Completed --> I[_handle_completed_frame]
    E -- HumanHandoff --> J[_handle_human_handoff_frame]
    E -- 其他/None --> D
```

### SearchFrame 路径

```mermaid
flowchart TD
    A[_handle_search_frame] --> B[调用 _search]
    B --> C{有检索结果?}
    C -- 是 --> D[_generate_rag_answer]
    D --> E{答案有效?}
    E -- 是 --> F[pop 栈帧record_pattern search 返回 action_send_text]
    E -- 否 --> G[闲聊降级]
    C -- 否 --> G[闲聊降级]
    G --> H{chitchat_enabled?}
    H -- 是 --> I[_generate_chitchat_answer]
    I --> J[pop 栈帧 record_pattern search 返回 action_send_text]
    H -- 否 --> K[默认降级]
    K --> L[pop 栈帧 record_pattern search action_default_fallback]
```

核心说明：
- 基于栈帧类型分发处理，不会在无关场景直接检索。
- SearchFrame 先检索，再 RAG 生成；失败后降级闲聊或默认。

关键函数：
- predict: 分发入口
- _handle_search_frame: 检索/降级主流程
- _search: 检索器调用与阈值过滤
- _generate_rag_answer: RAG 生成
- _generate_chitchat_answer: 闲聊生成

## 置信度来源说明

- 置信度由策略内部写死，不是模型动态产出。
- FlowPolicy 主要为 1.0，异常降级为 0.5。
- EnterpriseSearchPolicy 按分支固定 0.3 ~ 0.95。

## 读者速记版调用链

1) policy_node 决定是否走 CommandProcessor 或 PolicyEnsemble
2) PolicyEnsemble 按优先级遍历策略并选最佳预测
3) FlowPolicy 处理 active_flow，驱动 collect/action/完成
4) EnterpriseSearchPolicy 处理 Search/ChitChat/Completed 等栈帧并生成回复

## 常见扩展点

- 新策略：继承 Policy，实现 predict/should_predict
- 优先级调整：改 PolicyConfig.priority
- 置信度策略：把固定值改成可配置或可计算逻辑

