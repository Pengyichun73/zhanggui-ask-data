import uuid
from typing import Any

from sqlalchemy import exists, or_, select
from zhanggui.knowledge.visibility import readable_ids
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


def _pending_customers(pending, *, include_candidates=True):
    if not pending:
        return set()
    customers = {pending.get("customer_id"), (pending.get("context") or {}).get("customer_id")}
    if include_candidates and (pending.get("field") == "customer_id" or pending.get("kind") == "select_customer"):
        # 统一客服的 value 是操作标识，只有 entity_value 是客户。独立流程直接保存客户值。
        field = "entity_value" if pending.get("field") == "customer_id" else "value"
        candidates = [option.get(field) for option in pending.get("options", [])]
        if not candidates or not all(candidates):
            raise PlatformError("RESOURCE_NOT_FOUND", "无法核实原客服选项的客户范围。", 404)
        customers.update(candidates)
    if pending.get("kind") == "auto_dispatch":
        customers.update(_pending_customers(pending.get("pending_action"), include_candidates=include_candidates))
        retained = (pending.get("retained") or {}).get("service") or {}
        customers.update(_pending_customers(retained.get("pending_action"), include_candidates=include_candidates))
        customers.add(((retained.get("service") or {}).get("slots") or {}).get("user_id"))
    return {value for value in customers if value}


async def validate_customer_access(session, owner_id, result, *, pending=None, require_customer=False):
    context = result.get("service_context") or {}
    customers = {value for value in (
        ((result.get("service_case") or {}).get("customer_ref") or {}).get("source_id"),
        context.get("customer_id"),
        ((result.get("service") or {}).get("slots") or {}).get("user_id"),
    ) if value}
    # 选择前逐个核验候选。选择后，候选集合不能证明答复属于其中哪一位客户。
    customers.update(_pending_customers(pending, include_candidates=not require_customer))
    if require_customer and not customers:
        raise PlatformError("RESOURCE_NOT_FOUND", "无法核实原客服任务的客户范围。", 404)
    if customers:
        allowed = await session.scalars(select(CustomerGrant.customer_id).where(
            CustomerGrant.owner_id.collate("utf8mb4_bin") == owner_id,
            CustomerGrant.customer_id.in_(customers), CustomerGrant.source_system == "ecs",
            CustomerGrant.active.is_(True), reviewed("grant", CustomerGrant.owner_id, CustomerGrant.customer_id)))
        if not customers.issubset(set(allowed)):
            raise PlatformError("RESOURCE_NOT_FOUND", "当前业务范围不可访问。", 404)

    # 旧回答中的型号与手册仍须属于原商品，不能仅凭文档公开继续展示。
    for entry in result.get("capability_results") or []:
        if entry.get("capability_id") != "knowledge.retrieve" or entry.get("status") != "succeeded":
            continue
        data = entry.get("data") or {}
        scope = data.get("knowledge_scope") or {}
        pairs = {(item["document_id"], item["revision_id"]) for item in scope.get("documents", [])}
        if not pairs:
            continue
        sku = data.get("catalog_sku_id")
        if sku:
            from zhanggui.catalog.quality import readable_links
            allowed = readable_links(owner_id).where(DocumentLink.sku_id == sku).with_only_columns(
                DocumentLink.document_id, DocumentLink.revision_id, maintain_column_froms=True)
        else:
            product = (scope.get("product") or {}).get("product_id")
            line = next((item for item in context.get("items", [])
                         if item.get("line_id") == context.get("selected_line_id")), None)
            if not product or not line:
                raise PlatformError("RESOURCE_NOT_FOUND", "无法核实原订单型号。", 404)
            manual = KnowledgeApplicability
            allowed = select(manual.document_id, manual.revision_id).where(
                manual.product_id.collate("utf8mb4_bin") == product, manual.confirmed.is_(True),
                reviewed("manual", manual.product_id, manual.document_id, manual.revision_id),
                exists(select(SkuModelMapping.sku_id).where(
                    SkuModelMapping.product_id == product, SkuModelMapping.source_system == "ecs",
                    SkuModelMapping.sku_id.collate("utf8mb4_bin") == line["sku_id"],
                    SkuModelMapping.confirmed.is_(True), reviewed("sku", SkuModelMapping.product_id, SkuModelMapping.sku_id))))
        if not pairs.issubset(set((await session.execute(allowed)).tuples())):
            raise PlatformError("RESOURCE_NOT_FOUND", "原型号资料适用范围已变化。", 404)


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
    await validate_customer_access(session, record.owner_id, {"service_case": public_case(record)})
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
    if record.status in {"resolved", "closed"}:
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
                    await self._check_created_case(session, owner_id, session_id, prior.result_json)
                    return prior.result_json
                if session_record.mode != "auto":
                    raise PlatformError("CASE_MODE_CONFLICT", "服务问题只能使用独立的统一服务会话。", 409)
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
                    await self._check_created_case(session, owner_id, session_id, prior.result_json)
                    return prior.result_json
            raise PlatformError("CASE_CONFLICT", "服务问题创建冲突，请刷新会话。", 409) from None

    @staticmethod
    async def _check_created_case(session, owner_id, session_id, receipt):
        case = await session.scalar(select(ServiceCase).join(
            PlatformSession, PlatformSession.id == ServiceCase.session_id
        ).where(ServiceCase.id == receipt["case_id"], ServiceCase.session_id == session_id,
                ServiceCase.owner_id == owner_id, PlatformSession.owner_id == owner_id,
                PlatformSession.deleted_at.is_(None)))
        if case is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
        await validate_customer_access(session, owner_id, {"service_case": public_case(case)})
        await validate_customer_access(session, owner_id, {"service_case": receipt})

    @staticmethod
    async def _locked_case(session, owner_id: str, case_id: str) -> tuple[PlatformSession, ServiceCase]:
        # 先锁父会话，避免等锁前的普通查询固定旧快照，导致读不到刚提交的待办或关闭原因。
        parent_id = select(ServiceCase.session_id).where(
            ServiceCase.id == case_id, ServiceCase.owner_id == owner_id,
        ).scalar_subquery()
        parent = await session.scalar(select(PlatformSession).where(
            PlatformSession.id == parent_id, PlatformSession.owner_id == owner_id,
            PlatformSession.deleted_at.is_(None),
        ).with_for_update())
        if parent is None:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
        record = await case_for_session(session, parent)
        if record is None or record.id != case_id:
            raise PlatformError("RESOURCE_NOT_FOUND", "未找到该服务问题。", 404)
        await validate_customer_access(session, owner_id, {"service_case": public_case(record)})
        return parent, record

    async def get(self, owner_id: str, case_id: str) -> dict[str, Any]:
        async with self.sessions() as session, session.begin():
            session_record, record = await self._locked_case(session, owner_id, case_id)
            pending = session_record.state_json.get("pending_input")
            if pending or record.status == "waiting_input":
                from zhanggui.storage.repository import PlatformRepository, _waiting_run

                waiting = await _waiting_run(session, session_record)
                if (record.status != "waiting_input" or waiting is None or waiting.mode != "auto"
                        or waiting.input_json.get("case_id") != case_id):
                    raise PlatformError("STALE_INPUT", "原客服交互已变化，请重新读取。", 409)
                await PlatformRepository._check_result(session, waiting)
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
                    await validate_customer_access(session, owner_id, {"service_case": prior.result_json})
                    return prior.result_json
            raise PlatformError("CASE_CONFLICT", "服务问题更新冲突，请刷新当前状态。", 409) from None

    async def _command(
        self, owner_id: str, case_id: str, operation: str, payload: dict[str, Any],
    ) -> dict[str, Any]:
        digest = request_hash(operation, {"case_id": case_id, **payload})
        async with self.sessions() as session, session.begin():
            session_record, record = await self._locked_case(session, owner_id, case_id)
            # 等待父会话锁期间原命令可能已经提交，必须读取锁后的回执。
            prior = await session.get(CaseCommand, (owner_id, payload["idempotency_key"]), with_for_update=True)
            if prior:
                check_idempotency(prior.request_hash, digest)
                await validate_customer_access(session, owner_id, {"service_case": prior.result_json})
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
                answer = await session.scalar(select(PlatformRun).where(
                    PlatformRun.id == record.answer_run_id, PlatformRun.session_id == record.session_id,
                    PlatformRun.owner_id == owner_id, PlatformRun.capability_id == "orchestration.auto",
                    PlatformRun.status == "completed", PlatformRun.input_json["case_id"].as_string() == record.id,
                ))
                if answer is None or session_record.state_json.get("pending_input"):
                    raise PlatformError("STALE_ANSWER", "当前答复尚不可确认，请重新读取服务状态。", 409)
                from zhanggui.knowledge.governance import evidence_references, validate_relations
                from zhanggui.storage.repository import PlatformRepository
                await PlatformRepository._check_result(session, answer)
                await validate_relations(session, list(evidence_references(answer.result_json)), owner_id=owner_id, lock=True)
                transition(session, record, "resolved", "user_confirmed", record.answer_run_id)
            else:
                reason = payload["reason"]
                if record.status == "closed" or (reason == "archived_resolved") != (record.status == "resolved"):
                    raise PlatformError("INVALID_CASE_TRANSITION", "关闭原因与当前服务状态不匹配。", 409)
                pending = session_record.state_json.get("pending_input") or {}
                from zhanggui.storage.repository import _append_event, _waiting_run
                waiting = await _waiting_run(session, session_record)
                if (pending or record.status == "waiting_input") and (
                    record.status != "waiting_input" or waiting is None or waiting.mode != "auto"
                    or waiting.input_json.get("case_id") != record.id
                ):
                    raise PlatformError("STALE_INPUT", "原客服交互已变化，请刷新后重试。", 409)
                if waiting:
                    await validate_customer_access(session, owner_id, waiting.result_json or {},
                                                   pending=waiting.input_json.get("pending_action"))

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

    async def knowledge_scope(self, sku_id: str, collection: str, embedding_model: str, *, owner_id: str) -> dict[str, Any]:
        async with self.sessions() as session, session.begin():
            product = await self._product(session, sku_id)
            documents = await self._documents(session, product["product_id"], collection, embedding_model, owner_id=owner_id) if product else []
            return {"product": product, "documents": documents}

    async def catalog_knowledge_scope(self, sku_id: str, collection: str, embedding_model: str, *, owner_id: str) -> dict[str, Any]:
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
                DocumentLink.access_scope.in_(("public_catalog", "owner_scoped")),
                or_(DocumentLink.source_document_sha256.is_(None), DocumentLink.source_document_sha256 == KnowledgeDocument.sha256),
                KnowledgeDocument.id.in_(readable_ids(owner_id)),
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

    async def _documents(self, session: Any, product_id: str, collection: str, embedding_model: str, *, owner_id: str) -> list[dict[str, str]]:
        statement = select(
            KnowledgeApplicability.document_id, KnowledgeApplicability.revision_id,
            KnowledgeApplicability.basis, KnowledgeDocument.title,
        ).select_from(KnowledgeApplicability).join(
            KnowledgeDocument, KnowledgeDocument.id == KnowledgeApplicability.document_id,
        ).join(KnowledgeRevision, KnowledgeRevision.id == KnowledgeApplicability.revision_id).where(
            KnowledgeApplicability.product_id.collate("utf8mb4_bin") == product_id,
            KnowledgeApplicability.confirmed.is_(True), KnowledgeDocument.id.in_(readable_ids(owner_id)),
            reviewed("manual", KnowledgeApplicability.product_id, KnowledgeApplicability.document_id,
                     KnowledgeApplicability.revision_id),
            KnowledgeRevision.document_id == KnowledgeDocument.id,
            KnowledgeDocument.published_revision_id == KnowledgeRevision.id,
            KnowledgeRevision.status == "published", KnowledgeRevision.collection_name == collection,
            KnowledgeRevision.embedding_model == embedding_model,
            exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id),
        ).order_by(KnowledgeApplicability.document_id, KnowledgeApplicability.revision_id)
        return [dict(row) for row in (await session.execute(statement)).mappings()]

    async def revisions(self, product_id: str, collection: str, embedding_model: str, *, owner_id: str) -> list[str]:
        async with self.sessions() as session:
            return [document["revision_id"] for document in await self._documents(session, product_id, collection, embedding_model, owner_id=owner_id)]
