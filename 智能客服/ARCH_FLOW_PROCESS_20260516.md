# 智能客服 Flow 架构与执行流程（逐步解析）

【文档目的】
面向新同事，解释 smart_customer_ai 模块如何读取 YAML Flow、解析为步骤、在对话栈中推进并执行动作；同时说明对话状态在 JSON/MySQL 存储中的获取与持久化时机。本文包含逐步的代码元素级别说明。

【适用范围】
- Flow 定义与加载：ecs_demo/data/flows/*.yml
- 执行框架：smart_customer_ai/dialogue_understanding/flow
- 对话栈：smart_customer_ai/dialogue_understanding/stack
- 策略与图编排：smart_customer_ai/policies + smart_customer_ai/agent/graph
- Tracker 存储：smart_customer_ai/core/stores

【核心数据结构】
1) Flow 与 Step
- FlowStep.from_dict() 将 YAML step 解析为结构化对象
- Flow.from_dict() 负责构建 steps 列表，并补齐默认 next

2) Tracker 与 DialogueStack
- DialogueStateTracker 管理 slots、对话历史与 dialogue_stack
- DialogueStack 存放 StackFrame（其中 FlowStackFrame 记录 flow_id、step_id、slot_to_collect、completing）

3) Store
- TrackerStore 接口定义 save/retrieve/delete/keys
- JsonTrackerStore/MySQLTrackerStore 负责序列化与持久化

【整体执行链路（含图结构）】
Mermaid（LangGraph 编排）：
```mermaid
flowchart LR
    START --> understand
    understand --> policy
    policy -->|should_execute_action| action
    policy -->|should_execute_action| response
    action --> guard
    guard -->|should_continue| policy
    guard -->|should_continue| response
    response --> END
```

步骤说明：
1) Agent.handle_message() 获取或创建 Tracker
2) understand_node 解析用户输入为命令并更新 Tracker
3) policy_node 调用 PolicyEnsemble（FlowPolicy 优先）决定 action
4) action_node 执行动作并写回 Tracker
5) response_node 汇总输出
6) Agent.handle_message() 保存 Tracker

【YAML Flow 的读取与解析】
入口加载：
- Agent.load() 中使用 FlowLoader 加载 flows_path（默认 data/flows）
- FlowLoader.load() 支持目录或单文件
- _load_from_file() 读取 YAML，调用 _parse_flows_data()
- _parse_flows_data() 对 flows: {flow_id: {...}} 或直接 flow_id: {...} 兼容
- Flow.from_dict() 将 flow_id 和 flow_config 转为 Flow 实例

关键解析点：
- step_type 判定：
  - collect -> StepType.COLLECT
  - set_slot/set_slots -> StepType.SET_SLOT
  - if/condition -> StepType.CONDITION
  - link/call -> StepType.LINK/CALL
  - action 或其他 -> StepType.ACTION
- set_slots 解析：列表形式会被合并为单个 slots 字典
- next 缺省：若未指定 next，Flow.from_dict() 自动指向下一个 step

【命令生成与 Flow 启动】
1) understand_node
- 将用户输入封装为 UserMessage 并更新 Tracker
- 调用 LLMCommandGenerator.generate(tracker, domain, flows_list)
- 调用 CommandProcessor.process() 执行命令并更新 Tracker

2) StartFlowCommand.run()
- 检查 flow 是否存在
- tracker.start_flow(flow_id) -> DialogueStack.push_flow()
- flow_history 写入启动记录

3) CommandProcessor._determine_next_action()
- 若响应类型为 flow，设置 next_action = action_run_flow_{flow_id}
- policy_node 中会跳过 action_run_flow_ 前缀动作，交给 FlowPolicy 控制

【Flow 执行机制（FlowPolicy + FlowExecutor）】
1) FlowPolicy.predict()
- 仅在 tracker.active_flow 存在时启用
- 进入循环，调用 FlowExecutor.execute_next_step()
- 按返回的 ExecutionResult 决定下一步：
  - slot_to_collect -> 触发收集动作（utter_ask_xxx / action_ask_xxx）
  - action -> 执行动作并推进 step
  - flow_completed -> 结束 flow

2) FlowExecutor.execute_next_step()
- 根据 tracker.dialogue_stack 中 FlowStackFrame.step_id 获取当前 step
- 支持 ACTION/COLLECT/SET_SLOT/CONDITION/LINK/CALL/END

3) 收集步骤核心逻辑（COLLECT）
- 若 slot 未填充 -> 询问
- 若 ask_before_filling=True 且 slot_to_collect != slot_name：
  - 说明首次进入该步骤，清空槽位并询问
- 若 ask_before_filling=True 且 slot_to_collect == slot_name：
  - 说明用户刚填完，不再二次询问

4) collect 动作的降级机制
- 未指定 action：优先 utter_ask_{slot}
- 若 utter_ 无响应，action_node 使用 fallback_action（action_ask_{slot}）

【对话栈与状态存取时机】
1) 获取时机
- 每次 handle_message() 开始：
  - tracker_store.get_or_create_tracker(sender_id)
  - 若不存在，TrackerStore.create_tracker() 初始化 slots

2) 存储时机
- 每次 handle_message() 结束：
  - tracker_store.save(updated_tracker)
  - 实际保存的是 tracker.to_dict()

3) dialogue_stack 的更新
- StartFlowCommand.run() -> push FlowStackFrame
- FlowPolicy 在 collect 时更新 slot_to_collect
- FlowPolicy 在推进 step 时更新 FlowStackFrame.step_id
- FlowPolicy 在 flow 完成后 end_flow() 弹栈

【JSON / MySQL Store 数据读写时机】
1) JsonTrackerStore
- retrieve(): 在 handle_message() 开始被调用
- save(): 在 handle_message() 结束被调用
- 数据为 tracker.to_dict() 的完整快照

2) MySQLTrackerStore
- retrieve(): 同上，先初始化连接并读取 JSON 字段
- save(): 同上，UPSERT 写入 JSON 字段
- 连接初始化在第一次存取时触发 _ensure_initialized()

【Flow 逐步解析（按 YAML）】
以下按每个 flow 的 steps 逐步说明“进入哪里、取什么参数、更新什么状态”。

---
【flow_logistics.yml】

Flow: query_logistics_companys
- step_0: action_get_logistics_companys
  - StepType.ACTION
  - FlowExecutor._execute_action_step() 返回 action
  - FlowPolicy 触发 action_node 执行对应 Action

Flow: query_shipping_order_logistics
- step_0: set_slots
  - set_slots: [{goto: action_ask_order_id_shipped}]
  - FlowExecutor._execute_set_slot_step() -> tracker.set_slot("goto", "action_ask_order_id_shipped")
  - next 默认指向 step_1
- step_1: collect order_id
  - 未填充 -> 触发 utter_ask_order_id
  - 结果通过 /SetSlots 或 LLM 命令设置到 tracker
  - next 为条件列表：
    - if slots.order_id != "false" -> 执行内嵌 action_get_logistics_info
    - else -> END
  - 当条件满足时：
    - _get_nested_action() 提取 action_get_logistics_info
    - 执行动作并结束

---
【flow_order.yml】

Flow: switch_user_id
- step_0: collect user_id (ask_before_filling=true)
  - 进入时若已有值，首次进入会清空并询问
  - next: END

Flow: query_order_detail
- step_0: set_slots
  - 设置 goto=action_ask_order_id_before_completed_3_days
- step_1: collect order_id
  - if slots.order_id != "false" -> action_get_order_detail -> END
  - else -> END

Flow: modify_order_receive_info
- step_0: set_slots
  - 设置 goto=action_ask_order_id_before_delivered
- step_1: collect order_id
  - if slots.order_id != "false" -> goto step id "get_order_detail"
  - else -> END
- step_2 (id: get_order_detail): action_get_order_detail
- step_3: collect receive_id (ask_before_filling=true)
  - if receive_id == "false" -> END
  - if receive_id == "modify" -> goto select_modify_content
  - else -> goto confirm_receive_info
- step_4 (id: select_modify_content): collect modify_content
  - 按 modify_content 值进入不同子步骤：
    - "收货人姓名" -> collect receiver_name -> if_modify_continue
    - "收货人电话" -> collect receiver_phone -> if_modify_continue
    - "收货地址" -> collect receive_province/city/district/receive_street_address -> if_modify_continue
    - if receive_id == "modified" -> confirm_receive_info
    - else -> END
- step_5 (id: if_modify_continue): collect if_modify_continue
  - if true: set_slots receive_id=modified -> select_modify_content
  - else: confirm_receive_info
- step_6 (id: confirm_receive_info): collect set_receive_info
  - if true: action_ask_set_receive_info -> END
  - else: END

Flow: cancel_order
- step_0: set_slots
  - 设置 goto=action_ask_order_id_before_shipped
- step_1: collect order_id
  - if slots.order_id != "false" -> get_order_detail
  - else -> END
- step_2 (id: get_order_detail): action_get_order_detail
- step_3: collect if_cancel_order
  - if true: action_cancel_order -> END
  - else -> END

---
【flow_postsale.yml】

Flow: apply_postsale
- step ask_order: action_ask_order_id
- step collect_order: collect postsale_order_id
- step check_eligible: action_check_postsale_eligible
- step ask_type: utter_ask_postsale_type
- step collect_type: collect postsale_type
- step ask_reason: utter_ask_postsale_reason
- step collect_reason: collect postsale_reason
- step apply: action_apply_postsale

说明：该 flow 未显式指定 next，Flow.from_dict() 自动补齐顺序 next。

【动作执行与参数来源总结】
1) action 参数来源
- 来自 FlowStep.action 或由 collect 推导的 utter_ask_{slot}
- action_node 从 Action 注册表中按名称查找

2) slot 参数来源
- collect 由 user 输入或 /SetSlots payload 设置
- SetSlotCommand.run() 写入 tracker.slots

3) 条件判断参数来源
- FlowExecutor._evaluate_condition() 直接读取 tracker.get_slot()

【对话栈的存与取（关键时点）】
- StartFlowCommand.run(): push FlowStackFrame(flow_id, step_id=START)
- FlowExecutor._get_current_step_id(): 从 dialogue_stack.find_flow_frame() 读取 step_id
- FlowPolicy.advance_flow(): 更新 FlowStackFrame.step_id
- FlowPolicy collect 时：flow_frame.slot_to_collect = slot_name
- FlowPolicy 结束 flow：tracker.end_flow() -> pop_to_flow + pop

【二次开发建议（最小改动点）】
1) 新增/修改 Flow
- 直接编辑 data/flows/*.yml
- 确保 action_ 与 domain 中动作一致

2) 新增动作
- 在 actions/ 新增 Action 类
- Agent.load() 会自动扫描并注册

3) 自定义收集逻辑
- 修改 FlowExecutor._execute_collect_step()
- 或在 Action 中处理更复杂的输入验证

4) 扩展存储
- 新增 TrackerStore 子类并在 endpoints/config 配置中选择

【常见排查点】
- Flow 未生效：检查 FlowLoader 是否加载到 flows_path
- collect 无响应：检查 utter_ask_xxx 或 action_ask_xxx 是否注册
- slot 反复询问：检查 ask_before_filling + slot_to_collect 的状态
- 数据不持久化：检查 TrackerStore.save() 调用与配置
