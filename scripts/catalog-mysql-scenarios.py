import asyncio
import json
import os
from types import SimpleNamespace

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from zhanggui.admin.models import AdminAuditLog
from zhanggui.api.routes.catalog_management import apply_sku_specs
from zhanggui.catalog.canonical_dictionary import resolve_canonical_key
from zhanggui.catalog.models import Category, Product, Sku, SpecAttribute, SpecValue, SpecEvidenceAnchor, DocumentLink
from zhanggui.catalog.service import CatalogService
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.storage.models import Base


async def main():
    engine = create_async_engine(os.environ['QUEUE_ACCEPTANCE_MYSQL_URL'])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    tables = [model.__table__ for model in (Category, Product, Sku, SpecAttribute, SpecValue, AdminAuditLog,
                                           DocumentLink, SpecEvidenceAnchor, KnowledgeDocument, KnowledgeRevision, KnowledgeSource)]
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all, tables=tables)
    samples = {
        'sports-gear': [('重量', '920g', '自重约 920g'), ('厚度', '10mm', '厚 10mm'),
                        ('材质', '高密度 NBR 丁腈橡胶', '采用高密度 NBR 丁腈橡胶材质'), ('尺寸', '180×60cm', '垫面尺寸 180×60cm')],
        'routers': [('无线标准', 'Wi-Fi 6', '无线标准 Wi-Fi 6'), ('WAN 接口', '1个千兆网口', 'WAN 接口 1个千兆网口')],
        'digital-printers': [('重量', '2kg', '净重 2kg')],
        'clothing': [('面料成分', '纯棉', '面料成分：纯棉')],
        'food': [('配料表', '燕麦', '配料表：燕麦')],
        'beauty': [('核心成分', '甘油', '核心成分：甘油')],
    }
    counts = {}
    for category, fields in samples.items():
        description = '，'.join(field[2] for field in fields)
        if category == 'sports-gear':
            description = (description + '，含附件约 1,120g，净重 900g。') * 2
        items = [dict(raw_key=key, raw_value=value, source_excerpt=excerpt) for key, value, excerpt in fields]
        async with sessions.begin() as session:
            session.add(Category(id=category, name=category, slug=category))
            await session.flush()
            session.add(Product(id=category, name=category, brand='fixture', description=description, category_id=category))
            await session.flush()
            session.add(Sku(id=category, product_id=category, model_code=category, source_title='fixture', source_note='fixture'))
            for key, _, _ in fields:
                definition, _ = resolve_canonical_key(key, category)
                session.add(SpecAttribute(id=category + '-' + definition.canonical_key, category_id=category,
                            key=definition.canonical_key, label=definition.display_label, value_type=definition.value_type,
                            canonical_unit=definition.canonical_unit if definition.value_type == 'number' else None))

        async def submit(proposals, version):
            async def body():
                return dict(items=proposals, expected_catalog_version=version)
            state = SimpleNamespace(session_factory=sessions, settings=None)
            return await apply_sku_specs(category, SimpleNamespace(app=SimpleNamespace(state=state), json=body), 'fixture')

        first = await submit(items + items, 1)
        assert first['applied'] == len(items) and first['catalog_version'] == 2, first
        repeat = await submit(items, 2)
        assert repeat['applied'] == 0 and repeat['catalog_version'] == 2
        if category == 'sports-gear':
            for invalid in [[dict(items[0], raw_value='1,120g', source_excerpt='含附件约 1,120g')],
                            [dict(items[0], raw_value='900g', source_excerpt='净重 900g')],
                            [dict(items[0], source_document_sha256='a'*64)]]:
                rejected = await submit(invalid, 2)
                assert rejected['pending'] and rejected['applied'] == 0 and rejected['catalog_version'] == 2
        async with sessions() as session:
            rows = (await session.execute(select(SpecAttribute, SpecValue).join(SpecValue).where(SpecValue.sku_id == category))).all()
            assert len(rows) == len(items)
            for attribute, value in rows:
                spec = CatalogService.specification(attribute, value, {}, description)
                assert spec['evidence_origin'] == 'description_excerpt' and not value.source_document_sha256
                if attribute.value_type == 'number':
                    assert value.numeric_value == (2000 if category == 'digital-printers' else 920 if value.raw_key == '重量' else 10)
            counts[category] = len(rows)
    async with sessions() as session:
        assert await session.scalar(select(func.count()).select_from(AdminAuditLog)) == len(samples)
    await engine.dispose()
    print(json.dumps(dict(schema_version='catalog-mysql-acceptance.v1', status='passed', counts=counts)))


asyncio.run(main())
