# 掌柜智元 V2.0 — 统一提示词资源目录 (`backend/resources/prompts/`)

本目录集中管理后端全部 LLM 系统提示词与任务模板，由 `zhanggui.core.prompts`（`load_prompt` / `render_prompt`）按进程内 LRU 缓存加载。

## 命名与编写规范
1. **分域目录**：按业务域划分为 `workspace/`、`orchestration/`、`catalog/`、`knowledge/`、`analytics/`。
2. **可选 Frontmatter**：文件顶部可使用 `--- ... ---` 记录元数据（`id` / `domain` / `owner` / `version`），加载时自动剥离，不送入模型。
3. **安全占位符**：需要动态插值的变量统一使用 `{{variable}}`（双花括号）或 Python 原有 `{variable}`（仅限历史兼容模板），避免与 JSON 示例中的单花括号冲突。
4. **Docker 打包**：`backend/Dockerfile.application-update` 自动复制整个 `backend/resources/` 目录，新增或修改提示词无需调整构建脚本。

## 提示词索引
- `workspace/input_prefill_system.md` — 回合结束异步旁路预选（`ghost_prompt` + `follow_ups`）
- `workspace/typing_autocomplete_system.md` — 键入停顿 L3 轻量续写补全
- `orchestration/auto_router_system.md` — 统一工作台多目标能力路由分类
- `catalog/spec_extractor_system.md` — 商品原文受控规格与语义标签抽取
- `catalog/comparison_analysis_system.md` — 受控 AI 场景选型差异解读
- `catalog/document_binding_proposer_system.md` — AI 文档—商品绑定提案推理
- `catalog/sku_llm_enrich_system.md` — 后台单品简介与候选规格补全
- `knowledge/qa_answer.md` — 知识库溯源问答主提示词
- `analytics/extend_keywords.md` / `extend_keywords_metric.md` / `extend_keywords_value.md` — 问数检索关键词扩展
- `analytics/filter_table.md` / `filter_metric.md` — 问数候选表/指标筛选
- `analytics/generate_sql.md` / `correct_sql.md` — MySQL 8 只读 SQL 生成与反思纠错
