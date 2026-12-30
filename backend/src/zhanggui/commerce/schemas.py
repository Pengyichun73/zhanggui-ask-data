from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictCommerceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteItemInput(StrictCommerceModel):
    sku_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    quantity: int = Field(ge=1, le=999, default=1)
    evidence_fingerprint: str | None = Field(default=None, max_length=128)


class QuoteRequest(StrictCommerceModel):
    items: list[QuoteItemInput] = Field(min_length=1, max_length=20)


class QuoteItemOutput(StrictCommerceModel):
    sku_id: str
    zg_sku_id: str | None = None
    name: str
    brand: str
    model_code: str
    category_name: str
    quantity: int
    unit_price: float
    subtotal: float
    stock_count: int
    bridged: bool
    evidence_fingerprint: str | None = None


class QuoteResponse(StrictCommerceModel):
    items: list[QuoteItemOutput]
    total_amount: float
    pricing_disclaimer: str


class ReceiverInput(StrictCommerceModel):
    receiver_name: str = Field(min_length=1, max_length=40)
    receiver_phone: str = Field(min_length=5, max_length=32)
    province: str = Field(min_length=1, max_length=20)
    city: str = Field(min_length=1, max_length=20)
    district: str = Field(min_length=1, max_length=20)
    street_address: str = Field(min_length=1, max_length=48)


class CreateSandboxOrderRequest(StrictCommerceModel):
    source_type: Literal["sku_detail", "selection_list", "selection_plan"] = "sku_detail"
    source_plan_id: str | None = Field(default=None, max_length=64)
    idempotency_key: str = Field(min_length=8, max_length=128)
    items: list[QuoteItemInput] = Field(min_length=1, max_length=20)
    receiver: ReceiverInput
    pay_immediately: bool = True
    carrier_name: str | None = Field(default=None, max_length=20)


class AdvanceLogisticsRequest(StrictCommerceModel):
    carrier_name: str | None = Field(default=None, max_length=20)


class AnomalyToggleRequest(StrictCommerceModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=160)


class CreatePostsaleRequest(StrictCommerceModel):
    order_detail_id: str | None = Field(default=None, max_length=50)
    postsale_type: Literal["退款", "退货", "换货"]
    reason: str = Field(min_length=2, max_length=240)


class ReviewPostsaleRequest(StrictCommerceModel):
    action: Literal["approve", "reject", "complete"]
    note: str | None = Field(default=None, max_length=200)
