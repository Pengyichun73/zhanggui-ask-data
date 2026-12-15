from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text

from zhanggui.service.routing import ROUTING_VERSION


class DataCoverage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    skus: int = Field(ge=0)
    applicable_specifications: int = Field(ge=0)
    known_specifications: int = Field(ge=0)
    without_current_manual: int = Field(ge=0)
    without_image: int = Field(ge=0)
    published_documents: int = Field(ge=0)
    failed_revisions: int = Field(ge=0)
    unpublished_latest_revisions: int = Field(ge=0)
    expired_processing_leases: int = Field(ge=0)


class ServicePolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    routing_version: str
    worker_concurrency: int = Field(ge=1)
    run_timeout_seconds: float = Field(ge=0)
    maximum_model_calls: int = Field(ge=0)
    maximum_total_tokens: int = Field(ge=0)
    first_text_timeout_seconds: float = Field(ge=0)
    extractive_fallback: bool
    progressive_delivery: bool
    token_delivery: bool
    analytics_fast_path: bool


class ServiceReadiness(BaseModel):
    model_config = ConfigDict(extra="forbid")
    observed_at: datetime
    data: DataCoverage
    policy: ServicePolicy


async def read_service_readiness(session, settings) -> ServiceReadiness:
    row = (await session.execute(text("""
        SELECT
          (SELECT COUNT(*) FROM catalog_skus) AS skus,
          (SELECT COUNT(*) FROM catalog_skus s JOIN catalog_products p ON p.id=s.product_id
             JOIN catalog_spec_attributes a ON a.category_id=p.category_id
             LEFT JOIN catalog_spec_values v ON v.sku_id=s.id AND v.attribute_id=a.id
             WHERE v.quality IS NULL OR v.quality <> 'not_applicable') AS applicable_specifications,
          (SELECT COUNT(*) FROM catalog_spec_values WHERE quality='known') AS known_specifications,
          (SELECT COUNT(*) FROM catalog_skus s WHERE NOT EXISTS
             (SELECT 1 FROM catalog_document_links l JOIN knowledge_ingest_documents d ON d.id=l.document_id
              JOIN knowledge_ingest_revisions r ON r.id=d.published_revision_id
              WHERE l.sku_id=s.id AND l.confirmed=1 AND l.revision_id=r.id AND r.status='published')) AS without_current_manual,
          (SELECT COUNT(*) FROM catalog_skus s WHERE s.image_path IS NULL AND NOT EXISTS
             (SELECT 1 FROM catalog_galleries g JOIN catalog_images i ON i.id=g.default_image_id
              AND i.sku_id=g.sku_id WHERE g.sku_id=s.id)) AS without_image,
          (SELECT COUNT(*) FROM knowledge_ingest_documents d JOIN knowledge_ingest_revisions r
             ON r.id=d.published_revision_id WHERE r.status='published') AS published_documents,
          (SELECT COUNT(*) FROM knowledge_ingest_revisions WHERE status='failed') AS failed_revisions,
          (SELECT COUNT(*) FROM knowledge_ingest_documents d JOIN knowledge_ingest_revisions r
             ON r.id=d.latest_revision_id WHERE r.status <> 'published') AS unpublished_latest_revisions,
          (SELECT COUNT(*) FROM knowledge_ingest_revisions WHERE status IN ('parsing','chunking','embedding','indexing')
             AND (lease_expires_at IS NULL OR lease_expires_at<UTC_TIMESTAMP())) AS expired_processing_leases
    """))).mappings().one()
    return ServiceReadiness(observed_at=datetime.now(timezone.utc), data=DataCoverage(**row), policy=ServicePolicy(
        routing_version=ROUTING_VERSION, worker_concurrency=settings.worker_concurrency,
        run_timeout_seconds=settings.ai_run_timeout_seconds, maximum_model_calls=settings.ai_max_model_calls,
        maximum_total_tokens=settings.ai_max_total_tokens, first_text_timeout_seconds=settings.knowledge_first_text_timeout_seconds,
        extractive_fallback=settings.knowledge_extractive_fallback_enabled, progressive_delivery=settings.progressive_delivery_enabled,
        token_delivery=settings.knowledge_token_delivery_enabled, analytics_fast_path=settings.analytics_fast_path_enabled,
    ))
