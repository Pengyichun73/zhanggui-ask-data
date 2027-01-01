import json
from collections import defaultdict
from typing import Literal

from pydantic import Field, model_validator
from sqlalchemy.exc import SQLAlchemyError

from zhanggui.catalog.quality import readable_document
from zhanggui.catalog.schemas import CatalogQuery, Identifier, SpecFilter, StrictModel
from zhanggui.catalog.service import CatalogService, translate_catalog_error
from zhanggui.core.errors import PlatformError
from zhanggui.unified.contracts import request_hash


class CatalogContext(StrictModel):
    schema_version: Literal["catalog-context.v1"]
    context_id: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    context_version: int = Field(ge=1, le=9007199254740991)
    binding: Literal["unbound", "following", "pinned"]
    view: Literal["catalog", "product", "comparison"]
    sku_ids: list[Identifier] = Field(default_factory=list, max_length=4)
    category_id: Identifier | None = None
    domain: Identifier | None = None
    brand: str | None = Field(None, min_length=1, max_length=128)
    doc_status: Literal["all", "archived", "kb_manual", "source_only"] = "all"
    q: str = Field("", max_length=200)
    sort: Literal["name_asc", "model_asc", "brand_asc", "completeness_desc"] = "name_asc"
    offset: int = Field(0, ge=0, le=1000000)
    limit: int = Field(20, ge=1, le=100)
    filters: list[SpecFilter] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def check_binding(self):
        if len(set(self.sku_ids)) != len(self.sku_ids):
            raise ValueError("商品上下文不能包含重复型号")
        if len({(item.attribute_id, item.operator) for item in self.filters}) != len(self.filters):
            raise ValueError("同一规格属性与操作不能重复")
        if self.filters and self.category_id is None:
            raise ValueError("规格筛选必须选择类目")
        if (self.binding == "unbound" and self.sku_ids) or (self.binding == "pinned" and not self.sku_ids):
            raise ValueError("商品绑定状态与型号不一致")
        if self.view == "product" and self.binding != "unbound" and len(self.sku_ids) != 1:
            raise ValueError("商品详情上下文必须指定一个型号")
        if self.view == "comparison" and len(self.sku_ids) < 2:
            raise ValueError("规格摘录上下文至少需要两个型号")
        return self

    def request_value(self) -> dict:
        value = self.model_dump(mode="json")
        for field, default in (("domain", None), ("brand", None), ("doc_status", "all")):
            if value[field] == default:
                value.pop(field)
        return value


async def resolve_snapshot(session, context: CatalogContext, *, owner_id: str) -> dict:
    try:
        service = CatalogService(session, owner_id=owner_id)
        query = CatalogQuery(q=context.q, category_id=context.category_id, domain=context.domain, brand=context.brand,
                             doc_status=context.doc_status, sort=context.sort, offset=context.offset,
                             filters=json.dumps([item.model_dump() for item in context.filters]), limit=min(6, context.limit))
        candidates, _ = await service.repository.list_skus(query, context.filters)
        identifiers = context.sku_ids or [row[0].id for row in candidates]
        rows, attributes = await service.repository.context_rows(identifiers)
        values = {(value.sku_id, attribute.id): value for value, attribute in await service.repository.specifications(identifiers)}
        evidence_sources = await service.repository.published_evidence_sources(identifiers)
        if any(not any(attribute.id == attribute_id and attribute.category_id == rows[sku_id][1].category_id for attribute in attributes)
               for sku_id, attribute_id in values):
            raise ValueError("Stored context specification category mismatch")
        documents = defaultdict(list)
        for link in await service.repository.documents(identifiers):
            checked = readable_document(link)
            documents[link.sku_id].append({"id": checked.id, "document_id": checked.document_id, "revision_id": checked.revision_id,
                                         "title": checked.title, "confirmed": checked.confirmed, "basis": checked.basis})
        items = []
        for identifier in identifiers:
            row = rows.get(identifier)
            if row is None:
                raise PlatformError("CATALOG_SKU_NOT_FOUND", "商品不存在或未登记。", 404)
            specifications = [service.specification(attribute, values.get((identifier, attribute.id)), evidence_sources.get(identifier)) for attribute in attributes
                              if attribute.category_id == row[1].category_id]
            detail = service.card(row, specifications, len(documents[identifier]))
            items.append({"sku_id": identifier, "name": detail["name"], "brand": detail["brand"],
                          "model_code": detail["model_code"], "catalog_version": detail["catalog_version"],
                          "category_id": detail["category_id"], "specifications": [spec if spec["evidence_status"] != "contextual" else service.specification(attr, None)
                              for spec, attr in zip(specifications, (item for item in attributes if item.category_id == row[1].category_id))],
                          "documents": documents[identifier]})
        value = {"schema_version": "catalog-snapshot.v1", "request": context.request_value(), "items": items}
        return {**value, "fingerprint": request_hash("catalog.snapshot", value)}
    except (SQLAlchemyError, ValueError) as error:
        raise translate_catalog_error(error) from None


async def check_snapshot(sessions, expected: dict, *, owner_id: str) -> None:
    if not isinstance(expected, dict) or expected.get("schema_version") != "catalog-snapshot.v1":
        raise PlatformError("CATALOG_CONTEXT_INVALID", "商品快照缺失，请重新发起咨询。", 409)
    async with sessions() as session, session.begin():
        if session.get_bind().dialect.name == "mysql":
            await session.connection(execution_options={"isolation_level": "REPEATABLE READ"})
        await validate_snapshot(session, expected, owner_id=owner_id)


async def validate_snapshot(session, expected: dict, *, owner_id: str) -> None:
    if not isinstance(expected, dict) or expected.get("schema_version") != "catalog-snapshot.v1":
        raise PlatformError("CATALOG_CONTEXT_INVALID", "商品快照缺失，请重新发起咨询。", 409)
    current = await resolve_snapshot(session, CatalogContext.model_validate(expected["request"]), owner_id=owner_id)
    if current != expected:
        raise PlatformError("CATALOG_CONTEXT_CHANGED", "商品规格或资料关联已变化，请核对当前商品后重新咨询。", 409)
