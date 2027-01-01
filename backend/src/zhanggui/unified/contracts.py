import hashlib
import json
import re
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from zhanggui.core.errors import PlatformError
from zhanggui.service.intents import order_candidates
from zhanggui.service.routing import clause_goals, readonly_goals, selected_service_clauses

if TYPE_CHECKING:
    from zhanggui.core.config import Settings
    from zhanggui.service.repository import OrderDetail


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CapabilityResult(StrictModel):
    schema_version: Literal["service-capability.v1"] = "service-capability.v1"
    capability_id: str
    step_id: str
    status: Literal["succeeded", "awaiting_input", "not_found", "insufficient_evidence", "unavailable", "failed"]
    data: dict[str, Any] | None = None
    facts: list[dict[str, Any]] = Field(default_factory=list)
    evidence: list[dict[str, Any]] = Field(default_factory=list)
    interaction: dict[str, Any] | None = None
    warnings: list[dict[str, str]] = Field(default_factory=list)
    error: dict[str, Any] | None = None


class ContextItem(StrictModel):
    line_id: str
    sku_id: str
    name: str
    quantity: int | None


class ContextProduct(StrictModel):
    name: str
    model_code: str
    basis: str
    demo_mapping: bool


class ContextManual(StrictModel):
    document_id: str
    revision_id: str
    title: str
    basis: str


class ContextEvidence(StrictModel):
    evidence_id: str
    document_id: str
    revision_id: str
    title: str
    section: str
    excerpt: str
    page_start: int | None = None
    page_end: int | None = None


class ContextLogistics(StrictModel):
    tracking: str | None
    category: str | None


class ContextEligibility(StrictModel):
    eligibility: Literal["eligible", "ineligible", "undetermined"]
    reasons: list[str]
    missing_inputs: list[str]
    evaluated_at: str
    time_zone: str
    submitted: Literal[False]


class ServiceContext(StrictModel):
    schema_version: Literal["service-context.v1"] = "service-context.v1"
    case_id: str
    session_id: str
    run_id: str
    case_version: int
    observed_at: str
    query: str
    customer_id: str
    demo: bool
    order_id: str
    order_status: str
    items: list[ContextItem]
    selected_line_id: str | None
    product: ContextProduct | None = None
    manuals: list[ContextManual] = Field(default_factory=list)
    evidence: list[ContextEvidence] = Field(default_factory=list)
    logistics: list[ContextLogistics] | None = None
    eligibility: ContextEligibility | None = None
    warnings: list[str] = Field(default_factory=list)


def demo_mapping(scope: dict[str, Any]) -> bool:
    product = scope.get("product") or {}
    bases = [product.get("basis", ""), *(document["basis"] for document in scope.get("documents", []))]
    return any("演示映射" in basis for basis in bases)


def request_hash(operation: str, payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(
        {"operation": operation, "payload": payload}, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    ).encode()).hexdigest()


def check_idempotency(prior: str, expected: str) -> None:
    if prior != expected:
        raise PlatformError("IDEMPOTENCY_CONFLICT", "幂等键已用于不同请求。", 409)


def query_goals(query: str) -> list[str]:
    return readonly_goals(query)


def technical_question(query: str, model_code: str = "") -> str:
    separated = re.sub(r"(?:同时|并且|另外|然后|以及|并)(?=(?:检查|查询|查看|核查))", "；", query)
    clauses = []
    for clause in selected_service_clauses(separated):
        clause = clause.strip()
        if not clause or (re.search(r"订单|物流|售后|资格|签收|快递|退款|退货|保修", clause)
                          and "troubleshooting" not in clause_goals(clause)):
            continue
        clause = re.sub(
            r"^(?:请)?(?:根据|依据|参照).*?(?:手册|指南|说明书|资料)[》\s]*"
            r"(?:(?:提供|给出|说明))?(?:排查[：:])?[：:\s]*", "", clause,
        )
        if model_code:
            clause = re.sub(r"^" + re.escape(model_code) + r"\s*[：:]?\s*", "", clause, flags=re.IGNORECASE)
        if clause:
            clauses.append(clause)
    return "；".join(clauses)


def explicit_order_id(query: str) -> str | None:
    candidates = order_candidates(query, explicit=True)
    return candidates[0] if len(candidates) == 1 else None


def service_case_status(outcomes: list[dict[str, Any]], warnings: list[dict[str, Any]]) -> str:
    """执行层和落库层共同判定本轮实际请求的目标。"""
    if not outcomes or any(not isinstance(item, dict) or item.get("status") != "succeeded" for item in outcomes):
        return "needs_review"
    if any(isinstance(item, dict) and item.get("code") == "KNOWLEDGE_EXTRACTIVE_FALLBACK" for item in warnings):
        return "needs_review"
    return "answered"


def evaluate_eligibility(
    status_code: int | None, delivered_time: datetime | None, window_days: int, *, now: datetime,
) -> dict[str, Any]:
    version = request_hash("postsale.signed-whole-days.v1", {"window_days": window_days})[:16]
    result: dict[str, Any] = {
        "eligibility": "undetermined", "reasons": [], "missing_inputs": [],
        "rule_version": version, "evaluated_at": now.isoformat(), "submitted": False,
        "window_basis": "elapsed_whole_days",
    }
    if status_code is None:
        result["missing_inputs"] = ["status_code"]
    elif status_code < 330:
        result.update(eligibility="ineligible", reasons=["按当前配置规则，订单需先签收。"])
    elif delivered_time is None:
        result["missing_inputs"] = ["delivered_time"]
    elif delivered_time > now:
        result["reasons"] = ["签收时间晚于当前时间，需核查业务记录。"]
    elif (now - delivered_time).days > window_days:
        result.update(eligibility="ineligible", reasons=[f"按当前配置规则，已超过签收后 {window_days} 天的售后窗口。"])
    else:
        result.update(eligibility="eligible", reasons=[f"满足当前签收状态及 {window_days} 天窗口规则；未提交售后。"])
    return result


def service_eligibility(detail: "OrderDetail", settings: "Settings") -> tuple[dict[str, Any], str]:
    """各客服入口只做订单级初筛，不推断明细剩余额度。"""
    zone = ZoneInfo(settings.service_business_timezone)
    delivered = detail.delivered_time
    if delivered is not None and delivered.tzinfo is not None:
        delivered = delivered.astimezone(zone).replace(tzinfo=None)
    result = evaluate_eligibility(
        detail.status_code, delivered, settings.customer_postsale_window_days,
        now=datetime.now(zone).replace(tzinfo=None),
    )
    result["time_zone"] = settings.service_business_timezone
    if result["eligibility"] == "eligible":
        text = f"满足当前签收状态及 {settings.customer_postsale_window_days} 天窗口规则，商品明细是否可申请仍需核对。"
    elif result["eligibility"] == "ineligible":
        text = "不满足当前配置规则。" + " ".join(result["reasons"])
    else:
        missing = {"status_code": "订单状态缺失。", "delivered_time": "签收时间缺失。"}
        text = "暂无法确定。" + "".join(missing[key] for key in result["missing_inputs"]) + " ".join(result["reasons"])
    return result, f"订单 {detail.order_id} 的售后资格初筛\n{text}仅为规则检查，未提交售后申请。"
