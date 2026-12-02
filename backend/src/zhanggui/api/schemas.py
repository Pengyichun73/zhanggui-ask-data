from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from zhanggui.capabilities.registry import RunMode


class ApiModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CreateSessionRequest(ApiModel):
    mode: RunMode = RunMode.AUTO


class CreateSessionResponse(ApiModel):
    session_id: str
    version: int


class CreateRunRequest(ApiModel):
    query: str = Field(min_length=1, max_length=32000)
    mode: RunMode = RunMode.AUTO
    artifact_ids: list[str] = Field(default_factory=list, max_length=20)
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
        "result": run.result_json,
        "error": run.error_json,
        "created_at": run.created_at.isoformat(),
    }
