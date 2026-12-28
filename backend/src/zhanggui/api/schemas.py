from typing import Any

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from zhanggui.capabilities.registry import RunMode
from zhanggui.catalog.context import CatalogContext
from zhanggui.catalog.schemas import Identifier


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSessionRequest(ApiModel):
    mode: RunMode = RunMode.AUTO


class CreateSessionResponse(ApiModel):
    session_id: str
    version: int


class ExternalToolRequest(ApiModel):
    name: str = Field(pattern=r'^ext__[a-z][a-z0-9_]{1,46}__[A-Za-z][A-Za-z0-9_.-]{0,127}$')
    arguments: dict[str, JsonValue] = Field(default_factory=dict, max_length=30)


class CreateRunRequest(ApiModel):
    query: str = Field(min_length=1, max_length=32000)
    mode: RunMode = RunMode.AUTO
    artifact_ids: list[str] = Field(default_factory=list, max_length=20)
    idempotency_key: str = Field(min_length=1, max_length=128)
    case_id: str | None = Field(None, min_length=1, max_length=36)
    expected_case_version: int | None = Field(None, ge=1)
    catalog_context: CatalogContext | None = None
    external_mcp: ExternalToolRequest | None = None

    @model_validator(mode="after")
    def check_case_version(self):
        if self.external_mcp is not None and (self.mode != RunMode.AUTO or self.case_id or self.artifact_ids or self.catalog_context):
            raise ValueError('外接工具仅用于独立auto任务，不能混用商品、客服或附件上下文')
        if self.catalog_context is not None and not self.query.strip():
            raise ValueError("商品咨询问题不能为空白")
        if self.catalog_context is not None and (self.mode != RunMode.AUTO or self.case_id is not None or self.artifact_ids):
            raise ValueError("商品咨询仅用于auto模式，不能混用订单问题或附件")
        if (self.case_id is None) != (self.expected_case_version is None):
            raise ValueError("case_id 与 expected_case_version 必须同时提供")
        if self.case_id is not None and self.mode != RunMode.AUTO:
            raise ValueError("case_id 仅用于统一服务模式")
        return self


class CreateCaseRequest(ApiModel):
    catalog_sku_hint: Identifier | None = None
    session_id: str = Field(min_length=1, max_length=36)
    idempotency_key: str = Field(min_length=1, max_length=128)


class ConfirmCaseRequest(ApiModel):
    expected_case_version: int = Field(ge=1)
    answer_run_id: str = Field(min_length=1, max_length=36)
    idempotency_key: str = Field(min_length=1, max_length=128)


class CloseCaseRequest(ApiModel):
    expected_case_version: int = Field(ge=1)
    reason: str = Field(pattern="^(archived_resolved|user_ended)$")
    idempotency_key: str = Field(min_length=1, max_length=128)


class SubmitActionRequest(ApiModel):
    action_id: str = Field(min_length=1, max_length=128)
    service_version: int = Field(ge=1)
    idempotency_key: str = Field(min_length=1, max_length=128)


class SubmitInputRequest(ApiModel):
    interaction_id: str = Field(min_length=1, max_length=128)
    interaction_version: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=32000)
    idempotency_key: str = Field(min_length=1, max_length=128)
    case_id: str | None = Field(None, min_length=1, max_length=36)
    expected_case_version: int | None = Field(None, ge=1)

    @model_validator(mode="after")
    def check_case_version(self):
        if (self.case_id is None) != (self.expected_case_version is None):
            raise ValueError("case_id 与 expected_case_version 必须同时提供")
        return self


class AbandonInputRequest(ApiModel):
    interaction_id: str = Field(min_length=1, max_length=128)
    interaction_version: int = Field(ge=1)


class ApiErrorModel(ApiModel):
    code: str
    message: str


def encode_run(run: Any) -> dict[str, Any]:
    return {
        "run_id": run.id,
        "session_id": run.session_id,
        "mode": run.mode,
        "status": run.status,
        "result": None if run.status in {"cancelling", "cancelled", "failed", "interrupted"} else run.result_json,
        "error": run.error_json,
        "created_at": run.created_at.isoformat(),
        "attempt": run.attempt,
        "last_event_sequence": run.last_event_sequence,
        "next_action": {"waiting_input": "submit_input", "completed": "read_result", "failed": "read_error",
                        "interrupted": "read_error", "cancelled": "none"}.get(run.status, "follow_events"),
    }
