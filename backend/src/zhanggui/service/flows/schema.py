"""Flow 与 Domain 的类型化 schema。

`extra="forbid"` 拒绝未知结构字段；槽位名称等业务引用另由语义校验器检查。
`postsale_order_id` 错配属于未声明槽位，而不是未知结构字段。
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


END = "END"


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class SlotDefinition(StrictModel):
    type: Literal["text", "bool", "float", "categorical"] = "text"
    description: str = ""
    initial_value: Any = None
    mappings: list[dict[str, Any]] = Field(default_factory=list)


class Utterance(StrictModel):
    text: str
    buttons: list[dict[str, Any]] = Field(default_factory=list)


class Domain(StrictModel):
    version: str = "3.1"
    slots: dict[str, SlotDefinition] = Field(default_factory=dict)
    responses: dict[str, list[Utterance]] = Field(default_factory=dict)
    actions: list[str] = Field(default_factory=list)


class Branch(StrictModel):
    """条件分支及兼容 YAML 中独立的 else 分支。"""

    condition: str | None = Field(default=None, alias="if", min_length=1)
    then: str | InlineStep | Annotated[list[InlineStep], Field(min_length=1)] | None = None
    else_: str | InlineStep | Annotated[list[InlineStep], Field(min_length=1)] | None = Field(
        default=None, alias="else"
    )

    @model_validator(mode="after")
    def _valid_branch(self) -> "Branch":
        if self.condition is not None:
            if self.then is None:
                raise ValueError("if 分支必须指定 then 目标")
        elif self.else_ is None or self.then is not None:
            raise ValueError("分支必须指定 if / then 或 else")
        return self


class InlineStep(StrictModel):
    """`then` 分支内联的步骤（旧语法允许嵌套 collect/action/set_slots）。"""

    id: str | None = None
    action: str | None = None
    collect: str | None = None
    description: str | None = None
    ask_before_filling: bool = False
    next: str | Annotated[list[Branch], Field(min_length=1)] | None = None
    set_slots: list[dict[str, Any]] | dict[str, Any] | None = None

    @model_validator(mode="after")
    def _exactly_one_kind(self) -> "InlineStep":
        kinds = [self.action is not None, self.collect is not None, self.set_slots is not None]
        if sum(kinds) != 1:
            raise ValueError("内联步骤必须且只能指定 action / collect / set_slots 之一")
        if isinstance(self.next, list):
            defaults = [index for index, branch in enumerate(self.next) if branch.else_ is not None]
            if len(defaults) > 1 or (defaults and defaults[0] != len(self.next) - 1):
                raise ValueError("else 只能出现一次，且必须位于分支列表末尾")
        return self


class FlowStep(InlineStep):
    reset_after_flow_ends: bool = True


class Flow(StrictModel):
    name: str | None = None
    description: str = ""
    steps: list[FlowStep] = Field(min_length=1)
    persisted_slots: list[str] = Field(default_factory=list)
    slot_initial_values: dict[str, Any] = Field(default_factory=dict)


class FlowFile(StrictModel):
    version: str = "3.1"
    flows: dict[str, Flow]


Branch.model_rebuild()
InlineStep.model_rebuild()
FlowStep.model_rebuild()
