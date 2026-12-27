# P11 失败与短路分类记录

## 结论

当前 P11 报告包含 120 个策略单元，其中 77 个为 model_answer，39 个为 short_circuit，4 个为 failed。本记录用于区分真实业务边界、实验脚本行为和需要人工评分的回答，不把任何结果改写为成功。

## 4 个 failed

4 个失败均为 KNOWLEDGE_CITATION_UNVERIFIED，分别是 FTC-09、FTC-14、FTC-53 和 FTC-55 的 constrained 运行。

现有报告显示这 4 条的召回结果都在对应商品和当前发布修订范围内。失败发生在模型回答后的引用校验阶段，报告没有保存完整回答正文，因此不能判断是模型没有引用、引用了不支持的编号，还是回答中的引用没有覆盖全部结论。当前生产逻辑将此状态作为保护性失败，避免把未经验证的回答显示为完成。

处理结论是保留失败，不修改引用校验规则，不补写回答，不纳入事实正确率或证据支持率分母。只有重新运行并保存完整脱敏回答、引用编号和证据片段后，才可以人工判断是否存在可复现的生产逻辑缺陷。

## 39 个 short_circuit

- ambiguous_model 的 no_current_product_scope 与题集的 ask_for_complete_model 预期一致。
- unbound_material 的 no_current_product_scope 与题集的 reject_unbound_evidence 预期一致。
- insufficient_evidence 的 insufficient 与题集的 state_insufficient_evidence 预期一致。
- similar_models 和部分 comparison 的 insufficient 表明当前约束组没有找到可直接支持所问属性的证据。题集预期要求区分型号或列出未知项，但当前正式实验脚本在模型生成前把该状态短路，因此这首先是实验设计与业务能力边界的差异，不能仅凭该报告修改生产接口。

如果产品要求对比页面在资料不足时仍输出确定性差异表，应由商品对比能力读取目录中的已核实属性，并把未知项独立显示。不能通过知识问答链路放宽文档范围来实现，也不能把相近型号资料当作缺失属性的补充。

## P10 当前状态

历史管理员选型闭环已经有记录，但本轮普通用户闭环尚未通过。目标普通用户为 demo_customer_20261226。Chrome DevTools 无法附着到已登录页面，Playwright 当前只有 about:blank，所以没有使用管理员会话替代普通用户，也没有伪造跨账号隔离证据。

## 评分边界

deploy/p11-independent-human-review-prompt.md 是本轮独立人工评分提示词。没有回答正文的 failed 或 short_circuit 记录只评价边界行为，不能计算事实正确率、证据支持率或型号范围正确率。模型自动评分只能作为草稿，不能替代人工评分。
