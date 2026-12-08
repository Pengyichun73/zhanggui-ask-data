from typing import Annotated, Literal

from pydantic import Field, TypeAdapter, model_validator

from zhanggui.catalog.schemas import Identifier, SpecFilter, StrictModel


class CardItem(StrictModel):
    skuId: Identifier
    name: str = Field(min_length=1, max_length=255)
    brand: str = Field(min_length=1, max_length=128)
    modelCode: str = Field(min_length=1, max_length=191)
    catalogVersion: int = Field(ge=1)
    specificationSummary: list[Annotated[str, Field(min_length=1, max_length=512)]] = Field(max_length=4)
    documentCount: int = Field(ge=0, le=50)


class ProductCards(StrictModel):
    type: Literal["product_cards"]
    schemaVersion: Literal["catalog-blocks.v1"]
    items: list[CardItem] = Field(min_length=1, max_length=6)
    fallbackText: str = Field(min_length=1, max_length=2000)

    @model_validator(mode="after")
    def unique_items(self):
        if len({item.skuId for item in self.items}) != len(self.items):
            raise ValueError("商品卡不能包含重复型号")
        return self


class OpenProduct(StrictModel):
    kind: Literal["open_product"]
    skuId: Identifier


class HighlightSpec(StrictModel):
    kind: Literal["highlight_spec"]
    skuId: Identifier
    attributeId: Identifier


class OpenComparison(StrictModel):
    kind: Literal["open_comparison"]
    skuIds: list[Identifier] = Field(min_length=2, max_length=4)

    @model_validator(mode="after")
    def unique_skus(self):
        if len(set(self.skuIds)) != len(self.skuIds):
            raise ValueError("规格摘录不能包含重复型号")
        return self


class CatalogFilters(StrictModel):
    category_id: Identifier | None = None
    q: str = Field("", max_length=200)
    domain: Identifier | None = None
    brand: str | None = Field(None, min_length=1, max_length=128)
    doc_status: Literal["all", "archived", "kb_manual", "source_only"] = "all"
    filters: list[SpecFilter] = Field(default_factory=list, max_length=10)


class ApplyFilters(StrictModel):
    kind: Literal["apply_filters"]
    filters: CatalogFilters


Action = Annotated[OpenProduct | HighlightSpec | OpenComparison | ApplyFilters, Field(discriminator="kind")]


class UiAction(StrictModel):
    type: Literal["ui_action"]
    schemaVersion: Literal["storefront-actions.v1"]
    actionId: Identifier
    contextId: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    contextVersion: int = Field(ge=1, le=9007199254740991)
    action: Action
    fallbackText: str = Field(min_length=1, max_length=2000)


def validate_block(value: dict) -> dict:
    return TypeAdapter(ProductCards | UiAction).validate_python(value).model_dump(mode="json")


def card_item(item: dict) -> dict:
    summaries = []
    for spec in item["specifications"][:4]:
        if spec["quality"] != "known":
            value = "不适用" if spec["quality"] == "not_applicable" else "未确认"
        elif isinstance(spec["value"], bool):
            value = "是" if spec["value"] else "否"
        else:
            value = f'{spec["value"]}{spec["canonical_unit"] or ""}'
        summaries.append(f'{spec["label"]}：{value}')
    return {"skuId": item["sku_id"], "name": item["name"], "brand": item["brand"],
            "modelCode": item["model_code"], "catalogVersion": item["catalog_version"],
            "specificationSummary": summaries, "documentCount": len(item["documents"])}
