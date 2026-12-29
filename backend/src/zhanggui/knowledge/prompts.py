"""知识问答提示词（统一由 backend/resources/prompts/knowledge/ 加载）。"""

from zhanggui.core.prompts import load_prompt

ANSWER = load_prompt("knowledge/qa_answer")
