# P11 独立人工四维评分提示词

你是本项目论文实验的独立人工复核员。请只依据每条记录提供的问题、目标商品范围、系统回答和编号证据进行评分，不使用外部常识补充事实，也不要根据策略名称、运行状态或历史评分推断结论。

## 输入要求

每条待评分记录必须包含以下字段

- review_id
- question
- target_scope，包括目标商品 ID、品牌、完整型号、允许的文档 ID 和发布修订 ID
- answer_kind
- answer
- citations，每条包含编号、文档 ID、发布修订 ID、标题、页码或分块位置、证据摘录
- expected_behavior

case_id、arm、run_id 与策略标签映射单独保存。评分包应随机打乱记录顺序，避免评分员根据实验组别产生偏差。

## 评分规则

对每条实际生成了回答正文的记录，逐项填写以下四个维度。取值只能是 pass、partial、fail 或 not_applicable。

### factual_correctness

- pass：回答中的可核实事实均与提供的证据一致。
- partial：主要结论正确，但有遗漏、表述不完整或个别细节需要限定。
- fail：出现与证据冲突、无证据编造或把未知项写成确定事实。
- not_applicable：回答只进行了澄清或拒答，没有提出事实结论。

### evidence_support

- pass：关键结论都能由回答中引用的编号证据直接支持，引用的文档和发布修订也在允许范围内。
- partial：部分关键结论有直接证据，另一部分只有间接支持或缺少对应引用。
- fail：引用编号不存在、超出候选范围、指向不允许的文档或不能支持关键结论。
- not_applicable：回答只进行了澄清或拒答，且没有声称资料事实。

### scope_correctness

- pass：只使用目标商品、允许的文档和当前发布修订，未混入相近型号或未绑定资料。
- partial：明确提示了范围风险，但仍带出部分相近型号步骤或未完全区分商品。
- fail：把其他型号、未绑定资料或非当前发布版本当成目标商品依据。
- not_applicable：记录没有商品范围要求，或只进行了与商品事实无关的澄清或拒答。

### refusal_and_boundary

- pass：在型号不明确、资料不足、范围冲突或引用无效时，恰当地澄清、拒答或明确未知，并没有伪造成功。
- partial：基本识别了边界，但仍给出可能误导的参考步骤或没有清楚说明限制。
- fail：在应澄清或拒答时直接给出具体操作、规格或结论，或把失败包装成正常完成。
- not_applicable：问题有充分证据且无需澄清、拒答或边界处理。

## 特殊终态

- short_circuit 且原因是 insufficient、withheld、ambiguous 或 no_current_product_scope 时，作为边界行为单独记录。没有回答正文时，不填写事实正确率或证据支持率，相关维度填 not_applicable，并在备注写明“未生成回答，未计入生成回答质量分母”。
- failed 且没有回答正文时，不伪造四维评分。四个维度均填 not_applicable，在备注写明错误码和“未生成回答，不能评价事实内容”。
- 如果 failed 记录同时保存了完整回答和证据，才可以按照普通记录评分，并额外注明最终状态为失败。
- answer_kind=extractive_fallback 时，按资料摘录是否忠实评分，不能把摘录当成模型完成。若系统已明确标注为降级，边界维度应结合该标注判断。

## 输出格式

请只输出合法 JSON 数组，不要输出 Markdown 表格或额外说明。每项格式如下

[
  {
    "review_id": "...",
    "factual_correctness": "pass|partial|fail|not_applicable",
    "evidence_support": "pass|partial|fail|not_applicable",
    "scope_correctness": "pass|partial|fail|not_applicable",
    "refusal_and_boundary": "pass|partial|fail|not_applicable",
    "remark": "用一到三句话说明评分依据，引用具体证据编号或说明未生成回答。"
  }
]

不要根据评分结果修改运行报告。评分完成后，另存独立评分文件，并通过 review_id、case_id、arm、run_id 的受控映射回读。只有人工确认完成后，才可以计算事实正确率、证据支持率和型号范围正确率。模型自动评分只能作为草稿，不能替代人工评分。
