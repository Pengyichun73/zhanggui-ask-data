from dataclasses import dataclass
from typing import Any

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import authenticate


@dataclass(frozen=True, slots=True)
class PromptArgument:
    name: str
    description: str
    required: bool = False


@dataclass(frozen=True, slots=True)
class PromptDefinition:
    name: str
    description: str
    scope: str
    arguments: tuple[PromptArgument, ...] = ()


PROMPTS = (
    PromptDefinition(
        name="product_selection_assist",
        description="标准化工业品选型与规格对比引导模板（只读目录工具）。",
        scope="catalog.read",
        arguments=(
            PromptArgument("requirement", "用户的选型工况、接口或规格需求", True),
        ),
    ),
    PromptDefinition(
        name="knowledge_troubleshooting",
        description="基于归档手册、引用与图示证据的设备排查模板。",
        scope="ai.knowledge.read",
        arguments=(
            PromptArgument("symptom", "设备故障现象或待核查的技术问题", True),
            PromptArgument("model", "可选的设备型号或 SKU 标识", False),
        ),
    ),
    PromptDefinition(
        name="order_readonly_lookup",
        description="受控只读订单、物流与售后资格核查模板（严格遵守非财务红线）。",
        scope="ai.service.read",
        arguments=(
            PromptArgument("question", "待查询的订单或物流问题（不含金额/退款写入）", True),
        ),
    ),
)


class PromptService:
    def __init__(self, sessions, *, enabled: bool = False):
        self.sessions = sessions
        self.enabled = enabled

    async def list_prompts(self, authorization: str | None) -> list[dict[str, Any]]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        return [
            {
                "name": item.name,
                "description": item.description,
                "arguments": [
                    {"name": arg.name, "description": arg.description, "required": arg.required}
                    for arg in item.arguments
                ],
            }
            for item in PROMPTS
            if item.scope in principal.scopes
        ]

    async def get_prompt(self, authorization: str | None, name: str, arguments: dict[str, str] | None) -> dict[str, Any]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        prompt = next((item for item in PROMPTS if item.name == name), None)
        if prompt is None:
            raise PlatformError("MCP_PROMPT_NOT_FOUND", "请求的 MCP 提示词模板不存在。", 404)
        principal.require(prompt.scope)
        args = arguments or {}
        for arg in prompt.arguments:
            if arg.required and not str(args.get(arg.name, "")).strip():
                raise PlatformError("MCP_ARGUMENTS_INVALID", f"缺少必填模板参数：{arg.name}", 422)
        if name == "product_selection_assist":
            req = str(args["requirement"]).strip()[:400]
            content = (
                f"请基于掌柜智元商品目录工具（catalog_list_categories / catalog_search / catalog_get_sku）"
                f"针对以下需求进行只读选型分析并列出关键规格差异，严禁虚构未查询到的参数：\n需求：{req}"
            )
        elif name == "knowledge_troubleshooting":
            symptom = str(args["symptom"]).strip()[:400]
            model = str(args.get("model") or "").strip()[:80]
            prefix = f"设备型号：{model}\n" if model else ""
            content = (
                f"{prefix}请通过掌柜智元 AI 知识问答任务与受控原件/图示工具检索权威手册依据，"
                f"逐条给出排查步骤并标明引用文档与物理页码；资料未覆盖时明确说明：\n问题：{symptom}"
            )
        else:
            question = str(args["question"]).strip()[:400]
            content = (
                f"请先创建只读客服上下文（ai_create_service_case）再提交只读查询任务，"
                f"仅核查本人授权范围内的订单、物流或售后资格，不涉及金额财务数据，不执行写入动作：\n问题：{question}"
            )
        return {
            "description": prompt.description,
            "messages": [{"role": "user", "content": {"type": "text", "text": content}}],
        }
