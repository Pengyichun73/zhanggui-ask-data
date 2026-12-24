import asyncio
import hashlib
import json
import time
import uuid

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from zhanggui.catalog.models import DocumentLink, Product, Sku
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision


async def accept_ingest(sku_id):
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    report = {"scope": "controlled_demo_markdown_upload_publish_binding", "status": "running",
              "sku_id": sku_id, "checks": [], "mutations": [], "model_answer_review": "not_applicable"}

    def check(identifier, condition):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed"})
        if not condition:
            raise AssertionError(identifier)

    headers = {"origin": settings.app_auth_origins.split(",")[0].strip(),
               "x-knowledge-intent": "knowledge-admin.v1"}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                        "x-zhanggui-subject": "backend-acceptance-local"})
    try:
        async with sessions() as session:
            product = await session.scalar(select(Product).join(Sku, Sku.product_id == Product.id).where(Sku.id == sku_id))
            check("C.demo_product_guard", product is not None and product.brand == "后端验收演示")
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=30, trust_env=False) as client:
            identity = await establish_acceptance_session(client, {})
            check("C.real_identity", identity.get("authenticated") is True)
            access = await client.get("/api/v1/knowledge/access")
            check("C.upload_permission", access.status_code == 200 and access.json().get("can_manage") is True)
            marker = uuid.uuid4().hex
            filename = "acceptance-demo-" + marker + ".md"
            content = ("# 后端验收演示商品说明\n\n本文件为人工构造的验收资料，不代表真实品牌或市场商品。\n\n"
                       "## 适用范围\n仅适用于本批验收演示商品，不适用于其他型号。\n\n"
                       "## 可核对事实\n演示状态灯有三种状态：常亮表示就绪，慢闪表示等待输入，熄灭表示关闭。\n"
                       "演示复位操作需长按测试按钮七秒。本事实仅用于链路验收，不应指导真实设备操作。\n\n"
                       "独立验收标识：" + marker + "\n").encode("utf-8")
            digest = hashlib.sha256(content).hexdigest()
            report.update(filename=filename, content_sha256=digest, fixture_text=content.decode("utf-8"))
            intent = {"upload_mode": "new", "linked_sku_id": sku_id}
            preflight = await client.post("/api/v1/admin/knowledge/uploads/preflight",
                                          json={**intent, "filename": filename, "sha256": digest, "size_bytes": len(content)})
            check("C.preflight", preflight.status_code == 200)
            upload = await client.post("/api/v1/admin/knowledge/uploads", data=intent,
                                       files={"file": (filename, content, "text/markdown")})
            check("C.upload_accepted", upload.status_code == 202)
            receipt = upload.json()
            report["upload_receipt"] = receipt
            report["mutations"].append({"type": "knowledge_upload", "job_id": receipt["job_id"],
                                        "sku_id": sku_id, "retention": "retained_labeled_demo"})
            check("C.upload_hash", receipt.get("sha256") == digest)
            deadline = time.monotonic() + 180
            while True:
                response = await client.get("/api/v1/admin/knowledge/uploads/" + receipt["job_id"])
                check("C.receipt_read", response.status_code == 200)
                current = response.json()
                report["final_receipt"] = current
                if current["status"] in {"published", "failed", "needs_ocr", "deduplicated"}:
                    break
                if time.monotonic() >= deadline:
                    report.update(status="blocked", reason="upload_publication_timeout")
                    return report
                await asyncio.sleep(3)
            check("C.published", current["status"] == "published" and current.get("result_doc_id") == digest)
            async with sessions() as session:
                document = await session.get(KnowledgeDocument, digest)
                revision = await session.get(KnowledgeRevision, document.published_revision_id) if document else None
                check("C.current_revision", revision is not None and revision.status == "published")
                check("C.index_counts", revision.chunk_count > 0 and revision.embedded_chunks == revision.chunk_count
                      and revision.indexed_chunks == revision.chunk_count)
                link = await session.scalar(select(DocumentLink).where(DocumentLink.sku_id == sku_id,
                                                                       DocumentLink.document_id == digest,
                                                                       DocumentLink.revision_id == revision.id))
                check("C.bound_current_revision", link is not None)
                report.update(document_id=digest, revision_id=revision.id, collection_name=revision.collection_name,
                              chunk_count=revision.chunk_count, link_id=link.id)
            report["status"] = "passed"
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        await engine.dispose()
    return report
