import argparse
import asyncio

from sqlalchemy import exists, select, text

from zhanggui.commerce.models import CommerceLegacyReview
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_customer_engine, create_database_engine, create_session_factory
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.storage.models import utc_now_naive
from zhanggui.unified.models import CustomerGrant, KnowledgeApplicability, ProductModel, SkuModelMapping


def parser() -> argparse.ArgumentParser:
    command = argparse.ArgumentParser(description="显式配置统一服务授权与已确认的资料关联，不修改业务库")
    subcommands = command.add_subparsers(dest="operation", required=True)
    grant = subcommands.add_parser("grant")
    grant.add_argument("--owner-id", required=True)
    grant.add_argument("--customer-id", required=True)
    grant.add_argument("--demo", action="store_true")
    product = subcommands.add_parser("product")
    product.add_argument("--product-id", required=True)
    product.add_argument("--model-code", required=True)
    product.add_argument("--name", required=True)
    sku = subcommands.add_parser("sku")
    sku.add_argument("--sku-id", required=True)
    sku.add_argument("--product-id", required=True)
    sku.add_argument("--basis", required=True, help="关联依据；演示关联须明确包含“演示映射”，confirmed 不表示核验原订单实物")
    document = subcommands.add_parser("document")
    document.add_argument("--product-id", required=True)
    document.add_argument("--revision-id", required=True)
    document.add_argument("--basis", required=True, help="手册适用依据；演示关联须明确包含“演示映射”")
    for target in (grant, sku, document):
        target.add_argument("--verified-by", help="独立复核人标识，须与凭证引用同时提供")
        target.add_argument("--evidence-ref", help="已核实的独立凭证引用，不填写凭证内容")
    return command


async def configure(arguments: argparse.Namespace) -> None:
    reviewer = (getattr(arguments, "verified_by", None) or "").strip()
    evidence = (getattr(arguments, "evidence_ref", None) or "").strip()
    if bool(reviewer) != bool(evidence) or len(reviewer) > 191 or len(evidence) > 255:
        raise PlatformError("INVALID_INPUT", "请同时提供有效复核人和独立凭证引用。", 422)
    settings = load_settings()
    engine = create_database_engine(settings)
    customer_engine = create_customer_engine(settings)
    if engine is None:
        raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置平台数据库。", 503)
    try:
        async with create_session_factory(engine)() as session, session.begin():
            if arguments.operation in {"grant", "sku"}:
                if customer_engine is None:
                    raise PlatformError("DEPENDENCY_UNAVAILABLE", "请配置客服数据库。", 503)
                table, column, value = ("user_info", "user_id", arguments.customer_id) if arguments.operation == "grant" else ("sku_info", "sku_id", arguments.sku_id)
                async with customer_engine.connect() as customer:
                    business_id = await customer.scalar(text(f"SELECT {column} FROM {table} WHERE {column} = :value"), {"value": value})
                if business_id != value:
                    raise PlatformError("RESOURCE_NOT_FOUND", "业务对象不存在，未保存关联。", 404)
            if arguments.operation == "grant":
                model, key, values = CustomerGrant, (arguments.owner_id, "ecs", arguments.customer_id), {
                    "owner_id": arguments.owner_id, "source_system": "ecs", "customer_id": arguments.customer_id,
                    "active": True, "demo": arguments.demo,
                }
            elif arguments.operation == "product":
                model, key, values = ProductModel, arguments.product_id, {
                    "id": arguments.product_id, "model_code": arguments.model_code, "display_name": arguments.name,
                }
            elif arguments.operation == "sku":
                model, key, values = SkuModelMapping, ("ecs", arguments.sku_id), {
                    "source_system": "ecs", "sku_id": arguments.sku_id, "product_id": arguments.product_id,
                    "basis": arguments.basis, "confirmed": True,
                }
            else:
                revision = await session.get(KnowledgeRevision, arguments.revision_id)
                document = await session.get(KnowledgeDocument, revision.document_id) if revision else None
                if revision is None or document is None or revision.status != "published" or document.published_revision_id != revision.id:
                    raise PlatformError("REVISION_NOT_PUBLISHED", "只能关联当前已发布的文档版本。", 409)
                if revision.collection_name != settings.knowledge_ingest_collection or revision.embedding_model != settings.knowledge_embedding_model:
                    raise PlatformError("REVISION_MODEL_MISMATCH", "文档版本的集合或向量模型与当前查询配置不一致。", 409)
                published_source = await session.scalar(select(exists().where(KnowledgeSource.published_sha256 == document.id)))
                if not published_source:
                    raise PlatformError("REVISION_NOT_PUBLISHED", "文档缺少有效发布来源，未保存适用关联。", 409)
                model, key, values = KnowledgeApplicability, (arguments.product_id, document.id, revision.id), {
                    "product_id": arguments.product_id, "document_id": document.id, "revision_id": revision.id,
                    "basis": arguments.basis, "confirmed": True,
                }
            if arguments.operation in {"sku", "document"} and await session.get(ProductModel, arguments.product_id) is None:
                raise PlatformError("PRODUCT_NOT_FOUND", "请先登记确认的产品型号。", 404)
            existing = await session.get(model, key)
            if existing:
                if any(getattr(existing, name) != value for name, value in values.items()):
                    raise PlatformError("MAPPING_CONFLICT", "已有配置与本次不同，未覆盖原配置。", 409)
            else:
                session.add(model(**values))
            if evidence:
                # 仅显式核实当前元组，不从下单、演示标记、其他客户或其他修订继承凭据。
                if arguments.operation == "grant":
                    identity = ("grant", arguments.owner_id, arguments.customer_id, "")
                elif arguments.operation == "sku":
                    identity = ("sku", arguments.product_id, arguments.sku_id, "")
                else:
                    identity = ("manual", arguments.product_id, values["document_id"], arguments.revision_id)
                review = await session.get(CommerceLegacyReview, identity)
                if review is None:
                    session.add(CommerceLegacyReview(
                        kind=identity[0], subject_id=identity[1], reference_id=identity[2], revision_id=identity[3],
                        verified_by=reviewer, evidence_ref=evidence, verified_at=utc_now_naive(),
                    ))
                elif (review.verified_by, review.evidence_ref) != (reviewer, evidence):
                    raise PlatformError("MAPPING_CONFLICT", "已有独立复核记录，未覆盖。", 409)
        print("平台配置已保存。客户授权和资料映射须有独立核实凭据才生效。")
    finally:
        await engine.dispose()
        if customer_engine is not None:
            await customer_engine.dispose()


if __name__ == "__main__":
    asyncio.run(configure(parser().parse_args()))
