from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from zhanggui.core.errors import PlatformError


class StrictCommerceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class QuoteItemInput(StrictCommerceModel):
    sku_id: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
    quantity: int = Field(ge=1, le=999, strict=True)
    evidence_fingerprint: str | None = Field(default=None, max_length=128)


class CheckoutRequest(StrictCommerceModel):
    @field_validator("items", check_fields=False)
    @classmethod
    def distinct_items(cls, items):
        seen = set()
        fields = []
        for index, item in enumerate(items):
            if item.sku_id in seen:
                fields.append({"path": ["body", "items", index, "sku_id"], "code": "DUPLICATE_SKU",
                               "message": "此商品重复，请取消勾选重复行。"})
            seen.add(item.sku_id)
        if fields:
            raise PlatformError("DUPLICATE_SKU", "同一商品只能选择一次。", 422, {"fields": fields})
        return items


class QuoteRequest(CheckoutRequest):
    items: list[QuoteItemInput] = Field(min_length=1, max_length=50)


class CreateItemInput(QuoteItemInput):
    expected_unit_price: Decimal = Field(ge=0, max_digits=18, decimal_places=2)

    @field_validator("expected_unit_price", mode="before")
    @classmethod
    def numeric_price(cls, value):
        if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
            raise ValueError("请传入以元为单位的确认价。")
        return value


class QuoteItemOutput(StrictCommerceModel):
    sku_id: str
    name: str
    brand: str
    model_code: str
    category_name: str
    quantity: int
    unit_price: float
    subtotal: float
    stock_count: int
    shortage_quantity: int
    evidence_fingerprint: str | None = None


class QuoteResponse(StrictCommerceModel):
    round_id: str
    server_time: str
    can_submit: bool
    items: list[QuoteItemOutput]
    total_amount: float
    pricing_disclaimer: str


class ReceiverInput(StrictCommerceModel):
    province: str = Field(min_length=1, max_length=64)
    city: str = Field(min_length=1, max_length=64)
    district: str = Field(min_length=1, max_length=64)


class CreateSandboxOrderRequest(CheckoutRequest):
    round_id: str = Field(min_length=1, max_length=36)
    source_type: Literal["sku_detail", "selection_list", "selection_plan"] = "sku_detail"
    source_plan_id: str | None = Field(default=None, max_length=64)
    idempotency_key: str = Field(min_length=8, max_length=128)
    items: list[CreateItemInput] = Field(min_length=1, max_length=50)
    receiver: ReceiverInput
    pay_immediately: bool = Field(default=True, strict=True)
    carrier_name: str | None = Field(default=None, min_length=1, max_length=32)


class OrderCommandRequest(StrictCommerceModel):
    round_id: str = Field(min_length=1, max_length=36)
    idempotency_key: str = Field(min_length=8, max_length=128)
    expected_version: int = Field(ge=1, strict=True)


class AdvanceLogisticsRequest(OrderCommandRequest):
    carrier_name: str | None = Field(default=None, min_length=1, max_length=32)


class AnomalyToggleRequest(OrderCommandRequest):
    enabled: bool = Field(strict=True)
    reason: str | None = Field(default=None, max_length=160)


class CreatePostsaleRequest(OrderCommandRequest):
    order_detail_id: str = Field(min_length=1, max_length=50, pattern=r"^[A-Za-z0-9_-]+$")
    quantity: int = Field(ge=1, le=999, strict=True)
    postsale_type: Literal["退款", "退货", "换货"]
    reason: str = Field(min_length=2, max_length=240)

    @field_validator("reason")
    @classmethod
    def nonblank_reason(cls, value):
        if len(value.strip()) < 2:
            raise ValueError("请填写至少两个字的申请原因。")
        return value.strip()


class ReviewPostsaleRequest(OrderCommandRequest):
    action: Literal["approve", "reject", "complete"]
    note: str | None = Field(default=None, max_length=200)


class InspectPostsaleRequest(OrderCommandRequest):
    accepted_quantity: int = Field(ge=0, le=999, strict=True)
    note: str | None = Field(default=None, max_length=200)


class ShipPostsaleRequest(OrderCommandRequest):
    carrier_name: str = Field(min_length=1, max_length=32)


class AdvanceParcelRequest(OrderCommandRequest):
    leg: Literal["return", "replacement"]


class ParcelAnomalyRequest(AnomalyToggleRequest):
    leg: Literal["return", "replacement"]
