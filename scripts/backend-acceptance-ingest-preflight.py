import asyncio
from datetime import datetime, timezone
import json
from pathlib import Path

from sqlalchemy import func, select, text

from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.knowledge.ingestion.models import (
    ACTIVE_STATUSES, KnowledgeDocument, KnowledgeFigureAsset, KnowledgeRevision, KnowledgeUploadJob,
)


async def inspect_ingestion():
    settings = load_settings()
    engine = create_database_engine(settings)
    report = {
        "schema_version": "backend-ingest-preflight.v1",
        "created_at": datetime.now(timezone.utc).isoformat(),
        "scope": "readonly_ingestion_queue_and_runtime_configuration",
        "status": "pending",
        "business_writes_executed": False,
        "model_calls_executed": False,
        "workers_started_by_probe": False,
        "configuration": {
            "uploads_enabled": settings.knowledge_uploads_enabled,
            "directory_ingestion_enabled": settings.knowledge_ingest_enabled,
            "upload_directory_exists": Path(settings.knowledge_upload_dir).is_dir(),
            "database_pool_capacity": settings.database_pool_size + settings.database_max_overflow,
        },
    }
    if engine is None:
        report.update(status="blocked", reason="platform_database_not_configured")
        return report
    try:
        async with engine.connect() as connection:
            uploads = await connection.execute(select(KnowledgeUploadJob.status, func.count()).group_by(KnowledgeUploadJob.status))
            revisions = await connection.execute(select(KnowledgeRevision.status, func.count()).group_by(KnowledgeRevision.status))
            report["upload_status_counts"] = dict(uploads.all())
            report["revision_status_counts"] = dict(revisions.all())
            report["upload_worker_lock_held"] = (await connection.scalar(text(
                "SELECT IS_USED_LOCK('zg_knowledge_upload_worker')"))) is not None
            report["active_revision_leases"] = await connection.scalar(select(func.count()).select_from(KnowledgeRevision).where(
                KnowledgeRevision.status.in_(ACTIVE_STATUSES), KnowledgeRevision.lease_expires_at > func.utc_timestamp()))
            report["current_published_figures"] = await connection.scalar(select(func.count()).select_from(KnowledgeFigureAsset).join(
                KnowledgeDocument, KnowledgeDocument.id == KnowledgeFigureAsset.document_id).join(
                KnowledgeRevision, KnowledgeRevision.id == KnowledgeFigureAsset.revision_id).where(
                KnowledgeFigureAsset.status == "active", KnowledgeRevision.status == "published",
                KnowledgeDocument.published_revision_id == KnowledgeFigureAsset.revision_id))
        pending = sum(report["upload_status_counts"].get(status, 0) for status in ("accepted", "queued"))
        report["existing_pending_uploads"] = pending
        report["upload_queue_empty_and_unlocked"] = pending == 0 and not report["upload_worker_lock_held"]
        report["current_process_pool_sufficient_for_locked_worker"] = report["configuration"]["database_pool_capacity"] >= 3
        report["controlled_execution"] = {
            "entrypoint": "zhanggui.knowledge.ingestion.upload_worker.UploadWorker.process(job_id)",
            "required_checks": ["job_belongs_to_current_demo_owner", "job_links_only_current_demo_sku",
                                "content_hash_matches_demo_fixture", "named_worker_lock_acquired",
                                "process_only_explicit_job_id", "read_back_published_revision_and_binding"],
            "directory_scanner_required": False,
            "note": "队列为空只证明没有既有待处理上传；启动许可、模型调用和入库通过须由对应批次另行记录。",
        }
    except Exception as error:
        report.update(status="blocked", error_type=type(error).__name__)
    finally:
        await engine.dispose()
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(inspect_ingestion()), ensure_ascii=False))
