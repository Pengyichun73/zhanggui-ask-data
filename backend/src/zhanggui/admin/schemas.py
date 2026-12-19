from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["super_admin", "customer_user", "platform_admin", "catalog_admin", "knowledge_admin", "auditor", "operations_reader"]
Permission = Literal["accounts.manage", "admin.access", "catalog.manage", "knowledge.manage", "audit.read", "express.read", "customers.read", "catalog.read", "ai.propose", "ai.confirm"]


class AdminAccess(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    can_access_admin: bool
    roles: list[Role]
    permissions: list[Permission]


class AuditRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[a-f0-9]{32}$")
    action: str
    target_type: str
    target_id: str
    actor_label: str
    created_at: datetime


class AuditPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[AuditRecord] = Field(max_length=100)
    next_cursor: str | None = Field(pattern=r"^[A-Za-z0-9_-]{1,256}$")
