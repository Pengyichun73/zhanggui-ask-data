import re
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, field_validator

from zhanggui.catalog.admin_schemas import Command
from zhanggui.catalog.schemas import Fingerprint, Identifier, StrictModel

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class LabelCommand(StrictModel):
    command_type: Literal['catalog.variant_label.set']
    variant_label: Label

    @field_validator('variant_label')
    @classmethod
    def no_personal_data(cls, value):
        if re.search(r'[@\x00-\x1f\x7f]|\d{7,}', value):
            raise ValueError('型号标签不能包含邮箱、长个人编号或控制字符')
        return value


class CreateProposal(Command, LabelCommand):
    sku_ids: list[Identifier] = Field(min_length=1, max_length=50)

    @field_validator('sku_ids')
    @classmethod
    def unique_targets(cls, value):
        if len(value) != len(set(value)):
            raise ValueError('目标型号不能重复')
        return sorted(value)


class ResolveProposal(Command):
    expected_version: int = Field(strict=True, ge=1)
    preview_hash: Fingerprint
    reviewed: Literal[True]

    @field_validator('reviewed', mode='before')
    @classmethod
    def explicit_review(cls, value):
        if value is not True:
            raise ValueError('请先明确核对提案差异')
        return value


class ProposalChange(StrictModel):
    sku_id: Identifier
    model_code: str
    before: str | None
    after: str
    expected_version: int


class UpdatedSku(StrictModel):
    sku_id: Identifier
    catalog_version: int = Field(ge=1)


class ProposalResult(StrictModel):
    changed: list[UpdatedSku] = Field(max_length=50)
    projection_status: Literal['not_required']


class ProposalView(StrictModel):
    id: str = Field(pattern=r'^[a-f0-9]{32}$')
    command_type: Literal['catalog.variant_label.set']
    status: Literal['pending', 'confirmed', 'rejected', 'expired', 'conflicted']
    version: int
    target_count: int
    preview_hash: Fingerprint
    created_at: str
    expires_at: str
    resolved_at: str | None
    changes: list[ProposalChange]
    result: ProposalResult | None


class ProposalReceipt(StrictModel):
    found: bool
    proposal: ProposalView | None


class ProposalAccess(StrictModel):
    enabled: bool
    can_propose: bool
    can_confirm: bool
    command_types: list[Literal['catalog.variant_label.set']]
    max_targets: Literal[50] = 50
    ttl_seconds: Literal[300] = 300
