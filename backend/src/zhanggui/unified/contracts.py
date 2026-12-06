import hashlib
import json
import re
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from zhanggui.core.errors import PlatformError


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
    if any(word in query for word in ("取消订单", "修改地址", "修改收货", "提交售后", "申请退款", "申请退货", "申请换货")):
        raise PlatformError("ACTION_NOT_IMPLEMENTED", "当前统一服务仅支持查询，不执行订单或售后写入。", 501)
    goals = []
    if any(word in query for word in ("物流", "送达", "签收", "发货", "快递")):
        goals.append("logistics")
    if any(word in query for word in ("手册", "说明", "排查", "故障", "联网", "网络", "怎么用", "如何使用")):
        goals.append("troubleshooting")
    if any(word in query for word in ("售后", "保修", "资格", "能退", "能换")):
        goals.append("eligibility")
    if not goals and "订单" in query:
        goals.append("order")
    return goals


def technical_question(query: str, model_code: str = "") -> str:
    separated = re.sub(r"(?:同时|并且|另外|然后|以及|并)(?=(?:检查|查询|查看|核查))", "；", query)
    clauses = []
    for clause in re.split(r"[，,。；;？！?!\n]+", separated):
        clause = clause.strip()
        if not clause or re.search(r"订单|物流|售后|资格|签收|快递|退款|退货|保修", clause):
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
    match = re.search(r"订单号\s*(?:为|是|[:：])?\s*([A-Za-z0-9_-]{1,50})(?![A-Za-z0-9_-])", query)
    return match.group(1) if match else None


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
