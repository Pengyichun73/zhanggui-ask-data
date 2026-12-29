import re
from decimal import Decimal
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr, field_validator, model_validator

Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")]
Fingerprint = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
VENDOR_HOSTS = ("asus.com", "tendacn.com", "tenda.com.cn", "lenovo.com")


def vendor_url(value: str | None) -> str | None:
    if value is None:
        return None
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if len(value) > 2048 or re.search(r"[\s\x00-\x1f\x7f]", value) or parsed.scheme != "https" or parsed.username or parsed.password:
        raise ValueError("资料链接必须为无凭据的 HTTPS 地址")
    if parsed.port not in (None, 443) or not host or "." not in host or host in ("localhost", "127.0.0.1", "0.0.0.0"):
        raise ValueError("资料链接必须为有效的公网 HTTPS 域名")
    return value


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryData(StrictModel):
    id: Identifier
    parent_id: Identifier | None = None
    name: str = Field(min_length=1, max_length=128)
    slug: Identifier


class ProductData(StrictModel):
    id: Identifier
    category_id: Identifier
    brand: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=255)
    series: str | None = Field(None, max_length=128)
    description: str = Field(max_length=8000)


class SkuData(StrictModel):
    id: Identifier
    product_id: Identifier
    model_code: str = Field(min_length=1, max_length=191)
    variant_label: str | None = Field(None, max_length=128)
    catalog_version: int = Field(1, ge=1)
    source_title: str = Field(min_length=1, max_length=255)
    source_url: str | None = None
    source_note: str = Field(min_length=1, max_length=8000)
    image_path: str | None = None
    image_source_url: str | None = None
    image_license: str | None = Field(None, max_length=512)
    _urls = field_validator("source_url", "image_source_url")(vendor_url)

    @model_validator(mode="after")
    def check_image(self):
        if self.image_path is not None:
            if not re.fullmatch(r"/catalog-media/[A-Za-z0-9_/-]+\.(?:png|jpg|jpeg|webp|avif)", self.image_path) or "//" in self.image_path:
                raise ValueError("商品图片必须为受控本机静态资源路径")
            if not self.image_source_url or not self.image_license:
                raise ValueError("商品图片必须具有来源及展示许可说明")
        return self


class AttributeData(StrictModel):
    id: Identifier
    category_id: Identifier
    key: Identifier
    label: str = Field(min_length=1, max_length=128)
    value_type: Literal["number", "text", "boolean"]
    canonical_unit: str | None = Field(None, max_length=32)
    filterable: bool = True
    comparable: bool = True
    display_order: int = Field(0, ge=0, le=10000)

    @model_validator(mode="after")
    def check_unit(self):
        if self.value_type != "number" and self.canonical_unit is not None:
            raise ValueError("非数值属性不能声明数值单位")
        return self


class ValueData(StrictModel):
    sku_id: Identifier
    attribute_id: Identifier
    quality: Literal["known", "unknown", "not_applicable"]
    numeric_value: Decimal | None = Field(None, max_digits=24, decimal_places=8, allow_inf_nan=False)
    text_value: str | None = Field(None, max_length=255)
    boolean_value: StrictBool | None = None
    raw_value: str | None = Field(None, max_length=512)
    raw_unit: str | None = Field(None, max_length=32)
    source_title: str | None = Field(None, max_length=255)
    source_url: str | None = None
    source_document_sha256: Fingerprint | None = None
    source_excerpt: str | None = Field(None, max_length=2048)
    page_start: int | None = Field(None, ge=1)
    page_end: int | None = Field(None, ge=1)
    evidence_origin: Literal["published_document", "catalog_source", "description_excerpt", "unknown", "not_applicable", "blocked"] | None = None
    _url = field_validator("source_url")(vendor_url)

    @model_validator(mode="after")
    def check_evidence(self):
        populated = sum(value is not None for value in (self.numeric_value, self.text_value, self.boolean_value))
        if self.quality == "known":
            has_description_evidence = self.evidence_origin == "description_excerpt"
            if populated != 1 or not self.source_title or not self.source_excerpt or not (self.source_url or self.source_document_sha256 or has_description_evidence):
                raise ValueError("已知规格必须有唯一类型值与可定位来源")
        elif populated:
            raise ValueError("未知或不适用规格不能携带确定值")
        if self.page_end is not None and (self.page_start is None or self.page_end < self.page_start):
            raise ValueError("来源页码范围无效")
        return self


class DocumentData(StrictModel):
    id: Identifier
    sku_id: Identifier
    title: str = Field(min_length=1, max_length=255)
    document_id: Fingerprint | None = None
    revision_id: Fingerprint | None = None
    source_url: str | None = None
    source_document_sha256: Fingerprint | None = None
    basis: str = Field(min_length=1, max_length=1024)
    confirmed: bool = False
    _url = field_validator("source_url")(vendor_url)

    @model_validator(mode="after")
    def check_pair(self):
        if (self.document_id is None) != (self.revision_id is None):
            raise ValueError("归档文档与修订必须成对提供")
        if self.confirmed and self.document_id is None:
            raise ValueError("未关联平台归档的资料不能标为已确认")
        return self


class LegacyData(StrictModel):
    source_system: Identifier = Field(max_length=32)
    source_sku_id: Identifier = Field(max_length=50)
    sku_id: Identifier
    basis: str = Field(min_length=1, max_length=1024)
    demo_mapping: Literal[True] = True


class CatalogImport(StrictModel):
    schema_version: Literal["catalog-import.v1"] = "catalog-import.v1"
    batch_id: Identifier
    categories: list[CategoryData] = Field(max_length=200)
    products: list[ProductData] = Field(max_length=1000)
    skus: list[SkuData] = Field(max_length=1000)
    attributes: list[AttributeData] = Field(max_length=1000)
    values: list[ValueData] = Field(max_length=10000)
    documents: list[DocumentData] = Field(max_length=5000)
    legacy_links: list[LegacyData] = Field(default_factory=list, max_length=1000)

    @model_validator(mode="after")
    def check_relations(self):
        def indexed(items, identity):
            result = {identity(item): item for item in items}
            if len(result) != len(items):
                raise ValueError("数据清单存在重复标识")
            return result
        categories = indexed(self.categories, lambda item: item.id)
        products = indexed(self.products, lambda item: item.id)
        skus = indexed(self.skus, lambda item: item.id)
        attributes = indexed(self.attributes, lambda item: item.id)
        indexed(self.categories, lambda item: item.slug)
        indexed(self.attributes, lambda item: (item.category_id, item.key))
        indexed(self.values, lambda item: (item.sku_id, item.attribute_id))
        indexed(self.documents, lambda item: item.id)
        indexed(self.legacy_links, lambda item: (item.source_system, item.source_sku_id))
        for category in self.categories:
            visited = {category.id}
            parent = category.parent_id
            while parent is not None:
                if parent not in categories or parent in visited:
                    raise ValueError("类目父关系不存在或成环")
                visited.add(parent)
                parent = categories[parent].parent_id
        if any(item.category_id not in categories for item in self.products + self.attributes):
            raise ValueError("商品或属性引用了未声明类目")
        if any(item.product_id not in products for item in self.skus):
            raise ValueError("SKU引用了未声明产品")
        for value in self.values:
            sku, attribute = skus.get(value.sku_id), attributes.get(value.attribute_id)
            if sku is None or attribute is None or products[sku.product_id].category_id != attribute.category_id:
                raise ValueError("规格与SKU类目不匹配")
            typed = {"number": value.numeric_value, "text": value.text_value, "boolean": value.boolean_value}
            if value.quality == "known" and typed[attribute.value_type] is None:
                raise ValueError("规格值类型与属性声明不一致")
        if any(item.sku_id not in skus for item in self.documents + self.legacy_links):
            raise ValueError("资料或历史映射引用了未声明SKU")
        if any(sum(item.category_id == category for item in self.attributes) > 50 for category in categories):
            raise ValueError("单类目最多50项属性")
        if any(sum(item.sku_id == identifier for item in self.documents) > 50 for identifier in skus):
            raise ValueError("单SKU最多50项资料元信息")
        if any(sum(item.sku_id == identifier for item in self.legacy_links) > 100 for identifier in skus):
            raise ValueError("单SKU最多100项历史映射")
        return self


class SpecFilter(StrictModel):
    attribute_id: Identifier
    operator: Literal["eq", "gte", "lte"] = "eq"
    value: StrictStr | StrictBool
    unit: str | None = Field(None, max_length=32)


class CatalogQuery(StrictModel):
    q: str = Field("", max_length=200)
    category_id: Identifier | None = None
    domain: Identifier | None = None
    brand: str | None = Field(None, min_length=1, max_length=128)
    brands: list[str] = Field(default_factory=list, max_length=20)
    doc_status: Literal["all", "archived", "kb_manual", "source_only"] = "all"
    limit: int = Field(15, ge=1, le=100)
    offset: int = Field(0, ge=0, le=1000000)
    sort: Literal["name_asc", "model_asc", "brand_asc", "completeness_desc"] = "name_asc"
    filters: str = Field("[]", max_length=8000)

    @field_validator("brands")
    @classmethod
    def validate_brands(cls, value):
        if any(not isinstance(brand, str) or not 1 <= len(brand) <= 128 for brand in value):
            raise ValueError("品牌筛选值长度无效")
        return list(dict.fromkeys(value))


class ShelfQuery(CatalogQuery):
    summary_attributes: list[Identifier] = Field(default_factory=list, max_length=3)
