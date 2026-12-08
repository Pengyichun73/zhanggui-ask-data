from decimal import Decimal, InvalidOperation

from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from zhanggui.catalog.models import Category, DocumentLink, LegacySkuLink, Product, Sku, SpecAttribute, SpecValue
from zhanggui.catalog.schemas import CatalogQuery, SpecFilter
from zhanggui.core.errors import PlatformError


class CatalogRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def categories(self):
        categories = list((await self.session.scalars(select(Category).order_by(Category.name, Category.id).limit(201))).all())
        if len(categories) > 200:
            raise PlatformError("CATALOG_DATA_LIMIT", "类目数量超过当前目录上限。", 503)
        attributes = list((await self.session.scalars(select(SpecAttribute).order_by(SpecAttribute.display_order, SpecAttribute.id).limit(10001))).all())
        if len(attributes) > 10000:
            raise PlatformError("CATALOG_DATA_LIMIT", "属性数量超过当前目录上限。", 503)
        return categories, attributes

    async def list_skus(self, query: CatalogQuery, filters: list[SpecFilter]):
        conditions = []
        if query.category_id is not None:
            if await self.session.get(Category, query.category_id) is None:
                raise PlatformError("INVALID_CATALOG_FILTER", "指定类目不存在。", 422)
            conditions.append(Product.category_id == query.category_id)
        if query.q.strip():
            escaped = query.q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            pattern = "%" + escaped.lower() + "%"
            conditions.append(or_(*(func.lower(column).like(pattern, escape="\\") for column in (Product.name, Product.brand, Sku.model_code))))
        if filters and query.category_id is None:
            raise PlatformError("INVALID_CATALOG_FILTER", "规格筛选必须选择具体类目。", 422)
        attributes = {item.id: item for item in (await self.session.scalars(select(SpecAttribute).where(
            SpecAttribute.id.in_([item.attribute_id for item in filters])
        ))).all()} if filters else {}
        for item in filters:
            attribute = attributes.get(item.attribute_id)
            if attribute is None or attribute.category_id != query.category_id or not attribute.filterable:
                raise PlatformError("INVALID_CATALOG_FILTER", "筛选属性不属于当前类目或未开放筛选。", 422)
            if item.unit != attribute.canonical_unit:
                raise PlatformError("INVALID_CATALOG_FILTER", "筛选单位必须与属性规范单位一致。", 422)
            if attribute.value_type == "number":
                try:
                    number = Decimal(item.value) if isinstance(item.value, str) and len(item.value) <= 64 else Decimal("NaN")
                    if not number.is_finite() or abs(number) >= Decimal("1e16") or number.as_tuple().exponent < -8:
                        raise InvalidOperation
                except (InvalidOperation, ValueError):
                    raise PlatformError("INVALID_CATALOG_FILTER", "数值筛选必须是有界十进制字符串。", 422) from None
                column, value = SpecValue.numeric_value, number
            else:
                if item.operator != "eq" or (attribute.value_type == "boolean" and not isinstance(item.value, bool)) or (
                    attribute.value_type == "text" and (not isinstance(item.value, str) or len(item.value) > 255)
                ):
                    raise PlatformError("INVALID_CATALOG_FILTER", "文本和布尔属性只接受同类型等值筛选。", 422)
                column, value = (SpecValue.boolean_value if attribute.value_type == "boolean" else SpecValue.text_value), item.value
            comparison = column == value if item.operator == "eq" else column >= value if item.operator == "gte" else column <= value
            conditions.append(exists(select(SpecValue.sku_id).where(
                SpecValue.sku_id == Sku.id, SpecValue.attribute_id == item.attribute_id,
                SpecValue.quality == "known", comparison,
            )))
        statement = select(Sku, Product, Category).select_from(Sku).join(Product, Product.id == Sku.product_id).join(Category, Category.id == Product.category_id)
        total = await self.session.scalar(select(func.count()).select_from(Sku).join(Product).where(*conditions))
        order = (Product.name, Sku.id) if query.sort == "name_asc" else (Sku.model_code, Sku.id)
        rows = (await self.session.execute(statement.where(*conditions).order_by(*order).offset(query.offset).limit(query.limit))).all()
        return rows, int(total or 0)

    async def get_sku(self, identifier: str):
        return (await self.session.execute(select(Sku, Product, Category).select_from(Sku).join(
            Product, Product.id == Sku.product_id
        ).join(Category, Category.id == Product.category_id).where(Sku.id == identifier))).one_or_none()

    async def context_rows(self, identifiers: list[str]):
        rows = (await self.session.execute(select(Sku, Product, Category).select_from(Sku).join(
            Product, Product.id == Sku.product_id
        ).join(Category, Category.id == Product.category_id).where(Sku.id.in_(identifiers)))).all()
        categories = {row[1].category_id for row in rows}
        attributes = list((await self.session.scalars(select(SpecAttribute).where(
            SpecAttribute.category_id.in_(categories)
        ).order_by(SpecAttribute.display_order, SpecAttribute.id).limit(301))).all())
        if any(sum(attribute.category_id == category for attribute in attributes) > 50 for category in categories):
            raise PlatformError("CATALOG_DATA_LIMIT", "单类目规格数量超过当前读取上限。", 503)
        return {row[0].id: row for row in rows}, attributes

    async def specifications(self, identifiers: list[str]):
        if not identifiers:
            return []
        rows = (await self.session.execute(select(SpecValue, SpecAttribute).join(SpecAttribute).where(
            SpecValue.sku_id.in_(identifiers)
        ).order_by(SpecAttribute.display_order, SpecAttribute.id).limit(5001))).all()
        if len(rows) > 5000:
            raise PlatformError("CATALOG_DATA_LIMIT", "规格数量超过当前读取上限。", 503)
        return rows

    async def details(self, identifier: str):
        attributes = (await self.session.scalars(select(SpecAttribute).join(Product, Product.category_id == SpecAttribute.category_id).join(
            Sku, Sku.product_id == Product.id
        ).where(Sku.id == identifier).order_by(SpecAttribute.display_order, SpecAttribute.id).limit(51))).all()
        values = {value.attribute_id: value for value, _ in await self.specifications([identifier])}
        legacy = (await self.session.scalars(select(LegacySkuLink).where(LegacySkuLink.sku_id == identifier).limit(101))).all()
        if len(attributes) > 50 or len(legacy) > 100:
            raise PlatformError("CATALOG_DATA_LIMIT", "详情元信息超过当前读取上限。", 503)
        return attributes, values, legacy

    async def documents(self, identifiers: list[str]):
        if not identifiers:
            return []
        rows = (await self.session.scalars(select(DocumentLink).where(DocumentLink.sku_id.in_(identifiers)).order_by(DocumentLink.id).limit(5001))).all()
        if len(rows) > (50 if len(identifiers) == 1 else 5000):
            raise PlatformError("CATALOG_DATA_LIMIT", "资料元信息超过当前读取上限。", 503)
        return rows
