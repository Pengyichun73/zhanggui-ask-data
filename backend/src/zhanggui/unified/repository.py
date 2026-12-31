import uuid
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.exc import IntegrityError
from zhanggui.catalog.models import DocumentLink, LegacySkuLink, Product, Sku

from zhanggui.commerce.provenance import reviewed
from zhanggui.core.errors import PlatformError
from zhanggui.core.performance import timed
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource
from zhanggui.storage.models import PlatformRun, PlatformSession, utc_now_naive
from zhanggui.unified.contracts import ServiceContext, check_idempotency, request_hash
from zhanggui.unified.models import (
    CaseCommand, CaseEvent, CustomerGrant, KnowledgeApplicability, ProductModel, ServiceCase, SkuModelMapping,
)


def public_case(record: ServiceCase, close_reason: str | None = None) -> dict[str, Any]:
    scope = record.context_json
    return {
        **({'catalog_sku_hint': scope['catalog_sku_hint']} if scope.get('catalog_sku_hint') else {}),
        "case_id": record.id, "session_id": record.session_id, "version": record.version,
        "status": record.status, "answer_run_id": record.answer_run_id,
        "close_reason": close_reason if record.status == "closed" else None,
        "customer_ref": {"source_system": "ecs", "source_id": scope["customer_id"]} if scope.get("customer_id") else None,
        "order_ref": {"source_system": "ecs", "source_id": scope["order_id"]} if scope.get("order_id") else None,
        "order_line_ref": {"source_system": "ecs", "source_id": scope["line_id"]} if scope.get("line_id") else None,
        "product_id": scope.get("product_id"), "demo": bool(scope.get("demo")),
    }


def transition(session: Any, record: ServiceCase, status: str, reason: str, run_id: str | None = None) -> None:
    record.status = status
    record.version += 1
    record.updated_at = utc_now_naive()
    if status == "open":
        record.answer_run_id = None
    session.add(CaseEvent(
        case_id=record.id, version=record.version, status=status, reason=reason, run_id=run_id,
    ))


async def case_for_session(session: Any, session_record: PlatformSession) -> ServiceCase | None:
    case_id = getattr(session_record, "state_json", {}).get("case_id")
    if not case_id:
        return None
    record = await session.scalar(select(ServiceCase).where(
        ServiceCase.id == case_id, ServiceCase.session_id == session_record.id,
        ServiceCase.owner_id == session_record.owner_id,
    ).with_for_update().execution_options(populate_existing=True))
    if record is None:
        raise PlatformError("CASE_NOT_FOUND", "服务问题记录不存在。", 404)
    return record


async def prepare_case_run(session: Any, session_record: PlatformSession, payload: dict[str, Any]) -> None:
    record = await case_for_session(session, session_record)
    if record is None or record.id != payload.get("case_id"):
        raise PlatformError("CASE_REQUIRED", "请先为此会话创建服务问题。", 409)
    if record.version != payload.get("expected_case_version"):
        raise PlatformError("STALE_CASE", "服务问题已更新，请刷新后继续。", 409)
    if record.status in {"closed", "resolved"}:
        raise PlatformError("CASE_CLOSED", "该问题已结束，请新建服务问题。", 409)
    if session_record.state_json.get("pending_input"):
        raise PlatformError("PENDING_SERVICE_INPUT", "请先完成或放弃当前选择。", 409)
    transition(session, record, "open", "query_submitted")


async def finish_case(
    session: Any, run: PlatformRun, status: str, result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    value = dict(result or {})
    if (getattr(run, "capability_id", None) != "orchestration.auto"
            or "catalog_context" in run.input_json or not run.input_json.get("case_id")):
        return value
    record = await session.scalar(select(ServiceCase).where(
        ServiceCase.id == run.input_json.get("case_id"),
        ServiceCase.session_id == run.session_id, ServiceCase.owner_id == run.owner_id,
    ).with_for_update())
    if record is None:
        raise PlatformError("CASE_NOT_FOUND", "服务问题记录不存在。", 404)
    latest_id = await session.scalar(select(PlatformRun.id).where(
        PlatformRun.session_id == run.session_id, PlatformRun.owner_id == run.owner_id,
    ).order_by(PlatformRun.created_at.desc(), PlatformRun.id.desc()).limit(1))
    if latest_id != run.id or record.status in {"resolved", "closed"}:
        value.pop("_case_context", None)
        value.pop("_service_context", None)
        value["service_case"] = public_case(record)
        return value
    internal_context = value.pop("_case_context", None)
    service_context = value.pop("_service_context", None)
    if isinstance(internal_context, dict):
        scope = record.context_json.get('catalog_sku_hint')
        record.context_json = {**internal_context, **({'catalog_sku_hint': scope} if scope else {})}
    transition(session, record, status, "run_" + status, run.id)
    if status == "answered":
        record.answer_run_id = run.id
    value["service_case"] = public_case(record)
    if isinstance(service_context, dict) and status in {"answered", "needs_review"}:
        value["service_context"] = ServiceContext.model_validate({
            **service_context, "case_id": record.id, "session_id": record.session_id,
            "run_id": run.id, "case_version": record.version,
        }).model_dump(mode="json")
    return value


class CaseRepository:
    def __init__(self, sessions: Any) -> None:
        self.sessions = sessions

    async def create(self, owner_id: str, session_id: str, idempotency_key: str, catalog_sku_hint: str | None = None) -> dict[str, Any]:
        hint = {'catalog_sku_hint': catalog_sku_hint} if catalog_sku_hint else {}
        digest = request_hash("case.create", {"session_id": session_id, **hint})
        try:
            async with self.sessions() as session, session.begin():
                session_record = await session.scalar(select(PlatformSession).where(
                    PlatformSession.id == session_id, PlatformSession.owner_id == owner_id,
                    PlatformSession.deleted_at.is_(None),
                ).with_for_update())
                if session_record is None:
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
                prior = await session.get(CaseCommand, (owner_id, idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
                if session_record.state_json.get("catalog_thread"):
                    raise PlatformError("CATALOG_THREAD_CONFLICT", "商品咨询会话不能绑定订单问题，请新建服务会话。", 409)
                if session_record.state_json.get("case_id"):
                    raise PlatformError("CASE_ALREADY_EXISTS", "该会话已绑定服务问题。", 409)
                any_run = await session.scalar(select(PlatformRun.id).where(PlatformRun.session_id == session_id).limit(1))
                if any_run:
                    raise PlatformError("CASE_SESSION_REQUIRED", "请使用新会话创建服务问题，原会话记录保持不变。", 409)
                record = ServiceCase(
                    id=str(uuid.uuid4()), session_id=session_id, owner_id=owner_id,
                    status="open", version=1, context_json=hint,
                )
                session.add(record)
                await session.flush()
                session.add(CaseEvent(case_id=record.id, version=1, status="open", reason="created"))
                session_record.state_json = {**session_record.state_json, "case_id": record.id}
                result = public_case(record)
                session.add(CaseCommand(owner_id=owner_id, idempotency_key=idempotency_key, request_hash=digest, result_json=result))
                return result
        except IntegrityError:
            async with self.sessions() as session:
                if not await session.scalar(select(PlatformSession.id).where(
                    PlatformSession.id == session_id, PlatformSession.owner_id == owner_id, PlatformSession.deleted_at.is_(None)
                )):
                    raise PlatformError("RESOURCE_NOT_FOUND", "未找到该会话。", 404)
                prior = await session.get(CaseCommand, (owner_id, idempotency_key))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
            raise PlatformError("CASE_CONFLICT", "服务问题创建冲突，请刷新会话。", 409) from None

    async def get(self, owner_id: str, case_id: str) -> dict[str, Any]:
        async with self.sessions() as session, session.begin():
            record = await session.scalar(select(ServiceCase).where(ServiceCase.id == case_id, ServiceCase.owner_id == owner_id))
            if record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
            session_record = await session.scalar(select(PlatformSession).where(
                PlatformSession.id == record.session_id, PlatformSession.owner_id == owner_id,
                PlatformSession.deleted_at.is_(None),
            ).with_for_update())
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
            record = await case_for_session(session, session_record)
            pending = session_record.state_json.get("pending_input")
            close_reason = None
            if record.status == "closed":
                close_reason = await session.scalar(select(CaseEvent.reason).where(
                    CaseEvent.case_id == record.id, CaseEvent.version == record.version,
                    CaseEvent.status == "closed",
                ))
            result = public_case(record, close_reason)
            result["pending_input"] = pending
            return result

    async def command(
        self, owner_id: str, case_id: str, operation: str, payload: dict[str, Any],
    ) -> dict[str, Any]:
        try:
            return await self._command(owner_id, case_id, operation, payload)
        except IntegrityError:
            digest = request_hash(operation, {"case_id": case_id, **payload})
            await self.get(owner_id, case_id)
            async with self.sessions() as session:
                prior = await session.get(CaseCommand, (owner_id, payload["idempotency_key"]))
                if prior:
                    check_idempotency(prior.request_hash, digest)
                    return prior.result_json
            raise PlatformError("CASE_CONFLICT", "服务问题更新冲突，请刷新当前状态。", 409) from None

    async def _command(
        self, owner_id: str, case_id: str, operation: str, payload: dict[str, Any],
    ) -> dict[str, Any]:
        digest = request_hash(operation, {"case_id": case_id, **payload})
        async with self.sessions() as session, session.begin():
            record = await session.scalar(select(ServiceCase).where(ServiceCase.id == case_id, ServiceCase.owner_id == owner_id))
            if record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
            session_record = await session.scalar(select(PlatformSession).where(
                PlatformSession.id == record.session_id, PlatformSession.owner_id == owner_id,
                PlatformSession.deleted_at.is_(None),
            ).with_for_update())
            if session_record is None:
                raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
            record = await case_for_session(session, session_record)
            prior = await session.get(CaseCommand, (owner_id, payload["idempotency_key"]))
            if prior:
                check_idempotency(prior.request_hash, digest)
                return prior.result_json
            if record.version != payload["expected_case_version"]:
                raise PlatformError("STALE_CASE", "服务问题已更新，请刷新后继续。", 409)
            active = await session.scalar(select(PlatformRun.id).where(
                PlatformRun.session_id == record.session_id, PlatformRun.status.in_(("queued", "running", "cancelling")),
            ).limit(1))
            if active:
                raise PlatformError("CASE_BUSY", "请先停止正在执行的任务并等待结束。", 409)
            if operation == "confirm":
                if record.status != "answered" or record.answer_run_id != payload["answer_run_id"]:
                    raise PlatformError("STALE_ANSWER", "只能确认当前待确认的答复。", 409)
                answer = await session.scalar(select(PlatformRun.id).where(
                    PlatformRun.id == record.answer_run_id, PlatformRun.session_id == record.session_id,
                    PlatformRun.owner_id == owner_id, PlatformRun.capability_id == "orchestration.auto",
                    PlatformRun.status == "completed",
                ))
                if answer is None or session_record.state_json.get("pending_input"):
                    raise PlatformError("STALE_ANSWER", "当前答复尚不可确认，请重新读取服务状态。", 409)
                transition(session, record, "resolved", "user_confirmed", record.answer_run_id)
            else:
                reason = payload["reason"]
                if record.status == "closed" or (reason == "archived_resolved") != (record.status == "resolved"):
                    raise PlatformError("INVALID_CASE_TRANSITION", "关闭原因与当前服务状态不匹配。", 409)
                pending = session_record.state_json.get("pending_input") or {}
                waiting = await session.scalar(select(PlatformRun).where(
                    PlatformRun.id == pending.get("target_run_id"), PlatformRun.session_id == record.session_id,
                    PlatformRun.status == "waiting_input",
                ).with_for_update())
                if waiting:
                    from zhanggui.storage.repository import _append_event

                    waiting.status = "cancelled"
                    waiting.result_json = None
                    waiting.lease_owner = None
                    waiting.lease_expires_at = None
                    _append_event(session, waiting, "blocks.reset", {"attempt": waiting.attempt})
                    _append_event(session, waiting, "input.abandoned", {"reason": "case_closed"})
                    _append_event(session, waiting, "run.cancelled", {})
                session_record.state_json = {**session_record.state_json, "pending_input": None}
                session_record.version += 1
                transition(session, record, "closed", reason)
            result = public_case(record, payload["reason"] if operation == "close" else None)
            session.add(CaseCommand(owner_id=owner_id, idempotency_key=payload["idempotency_key"], request_hash=digest, result_json=result))
            return result


class ScopeRepository:
    async def catalog_order_links(self, sku_id: str) -> dict[str, bool]:
        async with self.sessions() as session:
            rows = await session.execute(select(LegacySkuLink.source_sku_id, LegacySkuLink.demo_mapping).where(
                LegacySkuLink.source_system == 'ecs', LegacySkuLink.sku_id == sku_id).limit(101))
            links = dict(rows.all())
            if len(links) > 100:
                raise PlatformError('CATALOG_DATA_LIMIT', '历史商品对应过多，请先核对目录映射。', 503)
            return links

    def __init__(self, sessions: Any) -> None:
        self.sessions = sessions

    @timed("authorization_ms")
    async def grants(self, owner_id: str) -> list[dict[str, Any]]:
        async with self.sessions() as session:
            rows = await session.scalars(select(CustomerGrant).where(
                CustomerGrant.owner_id.collate("utf8mb4_bin") == owner_id,
                CustomerGrant.source_system == "ecs", CustomerGrant.active.is_(True),
                reviewed("grant", CustomerGrant.owner_id, CustomerGrant.customer_id),
            ).order_by(CustomerGrant.customer_id).limit(101))
            return [{"customer_id": row.customer_id, "demo": row.demo} for row in rows]

    async def product(self, sku_id: str) -> dict[str, Any] | None:
        async with self.sessions() as session:
            return await self._product(session, sku_id)

    async def _product(self, session: Any, sku_id: str) -> dict[str, Any] | None:
        row = (await session.execute(select(ProductModel, SkuModelMapping).join(
            SkuModelMapping, SkuModelMapping.product_id == ProductModel.id,
        ).where(SkuModelMapping.source_system == "ecs", SkuModelMapping.sku_id.collate("utf8mb4_bin") == sku_id,
                SkuModelMapping.confirmed.is_(True),
                reviewed("sku", ProductModel.id, SkuModelMapping.sku_id)))).first()
        if row is None:
            return None
        product, mapping = row
        return {"product_id": product.id, "model_code": product.model_code, "name": product.display_name, "basis": mapping.basis}

    async def knowledge_scope(self, sku_id: str, collection: str, embedding_model: str) -> dict[str, Any]:
        async with self.sessions() as session, session.begin():
            product = await self._product(session, sku_id)
            documents = await self._documents(session, product["product_id"], collection, embedding_model) if product else []
            return {"product": product, "documents": documents}

    async def catalog_knowledge_scope(self, sku_id: str, collection: str, embedding_model: str) -> dict[str, Any]:
        async with self.sessions() as session, session.begin():
            row = (await session.execute(select(Sku, Product).join(
                Product, Product.id == Sku.product_id,
            ).where(Sku.id == sku_id))).first()
            if row is None:
                return {"product": None, "documents": []}
            sku, product = row
            statement = select(
                DocumentLink.document_id, DocumentLink.revision_id,
                DocumentLink.basis, KnowledgeDocument.title,
            ).join(KnowledgeDocument, KnowledgeDocument.id == DocumentLink.document_id).join(
                KnowledgeRevision, KnowledgeRevision.id == DocumentLink.revision_id,
            ).where(
                DocumentLink.sku_id == sku_id, DocumentLink.confirmed.is_(True),
                KnowledgeRevision.document_id == KnowledgeDocument.id,
                KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
                KnowledgeRevision.status == "published", KnowledgeRevision.collection_name == collection,
                KnowledgeRevision.embedding_model == embedding_model,
                exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
            ).order_by(DocumentLink.document_id, DocumentLink.revision_id)
            documents = [dict(item) for item in (await session.execute(statement)).mappings()]
            return {"product": {"product_id": product.id, "model_code": sku.model_code,
                                "name": product.name, "catalog_version": sku.catalog_version},
                    "documents": documents}

    async def _documents(self, session: Any, product_id: str, collection: str, embedding_model: str) -> list[dict[str, str]]:
        statement = select(
            KnowledgeApplicability.document_id, KnowledgeApplicability.revision_id,
            KnowledgeApplicability.basis, KnowledgeDocument.title,
        ).select_from(KnowledgeApplicability).join(
            KnowledgeDocument, KnowledgeDocument.id == KnowledgeApplicability.document_id,
        ).join(KnowledgeRevision, KnowledgeRevision.id == KnowledgeApplicability.revision_id).where(
            KnowledgeApplicability.product_id.collate("utf8mb4_bin") == product_id,
            KnowledgeApplicability.confirmed.is_(True),
            reviewed("manual", KnowledgeApplicability.product_id, KnowledgeApplicability.document_id,
                     KnowledgeApplicability.revision_id),
            KnowledgeRevision.document_id == KnowledgeDocument.id,
            KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
            KnowledgeRevision.status == "published", KnowledgeRevision.collection_name == collection,
            KnowledgeRevision.embedding_model == embedding_model,
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        ).order_by(KnowledgeApplicability.document_id, KnowledgeApplicability.revision_id)
        return [dict(row) for row in (await session.execute(statement)).mappings()]

    async def revisions(self, product_id: str, collection: str, embedding_model: str) -> list[str]:
        async with self.sessions() as session:
            return [document["revision_id"] for document in await self._documents(session, product_id, collection, embedding_model)]
