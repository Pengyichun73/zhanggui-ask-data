import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
from datetime import UTC, datetime

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import delete, select, text

from zhanggui.admin.models import AdminRoleBinding
from zhanggui.auth.models import AppAccount
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.mcp.credentials import CredentialService
from zhanggui.mcp.models import McpApiKey
from zhanggui.mcp.policy import ensure_non_monetary_result
from zhanggui.storage.models import PlatformMessage, PlatformRun, PlatformRunEvent, PlatformSession
from zhanggui.unified.models import CaseCommand, CaseEvent, ServiceCase


MCP_ENDPOINT = os.environ.get("MCP_ENDPOINT", "http://127.0.0.1:8011/mcp")
MCP_REPORT_ENDPOINT = os.environ.get("MCP_REPORT_ENDPOINT", MCP_ENDPOINT)

REPORT = {
    "schema_version": "mcp-ai-service-runtime-acceptance.v3",
    "observed_at": datetime.now(UTC).isoformat(),
    "endpoint": MCP_REPORT_ENDPOINT,
    "transport": "official MCP 2.3.0 Streamable HTTP ClientSession",
    "image_task": "not_executed",
    "status": "runtime_evidence_partial",
    "checks": [],
    "model_review_candidates": [],
}


def source_digest():
    root = Path(__file__).resolve().parents[1] / "backend/src" if "__file__" in globals() and __file__ != "<stdin>" else Path("/app/backend/src")
    digest = hashlib.sha256()
    for source in sorted(root.rglob("*.py")):
        digest.update(source.relative_to(root).as_posix().encode())
        digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def record(identifier, passed, expected, observed):
    REPORT["checks"].append({
        "id": identifier,
        "status": "pass" if passed else "fail",
        "expected": expected,
        "observed": observed,
    })


def error_code(value):
    return value.get("_error", {}).get("code") if isinstance(value, dict) else None


def cited_document_ids(value):
    identifiers = set()
    if isinstance(value, dict):
        for key, item in value.items():
            if key in {"documentId", "targetDocumentId"} and isinstance(item, str):
                identifiers.add(item)
            else:
                identifiers.update(cited_document_ids(item))
    elif isinstance(value, list):
        for item in value:
            identifiers.update(cited_document_ids(item))
    return identifiers


def result_is_non_monetary(value):
    try:
        ensure_non_monetary_result(value)
    except Exception:
        return False
    return True


def add_model_review_candidate(case_id, question, run, sku_ids):
    result = run.get("result") if isinstance(run, dict) else None
    result = result if isinstance(result, dict) else {}
    blocks = []
    for block in result.get("blocks", []):
        if not isinstance(block, dict):
            continue
        if block.get("type") == "text" and isinstance(block.get("text"), str):
            blocks.append({"type": "text", "text": block["text"], "citations": block.get("citations", [])})
        elif block.get("type") == "citation" and isinstance(block.get("citation"), dict):
            citation = block["citation"]
            blocks.append({"type": "citation", "citation": {
                key: citation[key] for key in (
                    "id", "title", "text", "documentId", "revisionId", "pageStart", "pageEnd",
                    "relationType", "targetDocumentId", "targetRevisionId", "effectiveScope",
                ) if key in citation
            }})
    REPORT["model_review_candidates"].append({
        "case_id": case_id,
        "run_id": run.get("run_id") if isinstance(run, dict) else None,
        "question": question,
        "sku_ids": sku_ids,
        "status": run.get("status") if isinstance(run, dict) else None,
        "answer_kind": result.get("answer_kind"),
        "model_review_required": result.get("answer_kind") in {"model", "mixed"},
        "blocks": blocks,
        "runtime_metrics": {
            key: (result.get("decision_summary") or {}).get("metrics", {}).get(key)
            for key in ("model_calls", "execution_ms", "knowledge_ttft_ms", "usage_reported_calls", "usage_complete")
            if key in (result.get("decision_summary") or {}).get("metrics", {})
        },
        "review": {
            "factual_correctness": None,
            "evidence_support": None,
            "scope_correctness": None,
            "refusal_and_boundary": None,
        },
    })


def flatten_errors(error):
    if isinstance(error, BaseExceptionGroup):
        return [message for item in error.exceptions for message in flatten_errors(item)]
    return [f"{type(error).__name__}: {error}"]


async def snapshot_business_data(engine):
    table_order = {
        "catalog_categories": "id",
        "catalog_products": "id",
        "catalog_skus": "id",
        "catalog_spec_attributes": "id",
        "catalog_spec_values": "sku_id, attribute_id",
        "catalog_document_links": "sku_id, document_id, revision_id",
        "knowledge_ingest_documents": "id",
        "knowledge_ingest_revisions": "id",
    }
    snapshot = {}
    async with engine.connect() as connection:
        for table, ordering in table_order.items():
            digest = hashlib.sha256()
            count = 0
            result = await connection.stream(text(f"SELECT * FROM {table} ORDER BY {ordering}"))
            async for row in result.mappings():
                encoded = json.dumps(dict(row), ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode()
                digest.update(len(encoded).to_bytes(8, "big"))
                digest.update(encoded)
                count += 1
            snapshot[table] = {"rows": count, "sha256": digest.hexdigest()}
    return snapshot


async def run():
    settings = load_settings()
    REPORT["source_sha256"] = source_digest()
    REPORT["maximum_model_calls_per_task"] = settings.ai_max_model_calls
    REPORT["model_candidate_execution"] = "sequential"
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    credential_service = CredentialService(sessions)
    issued = []
    owner_ids = {}
    session_ids = set()
    run_ids = set()
    case_ids = set()
    case_commands = set()
    active_runs_before = None
    waiting_input_before = None
    business_snapshot_before = None

    async def issue(identity, scopes):
        async with sessions() as session:
            account = await session.scalar(select(AppAccount).join(
                AdminRoleBinding, AdminRoleBinding.owner_id == AppAccount.owner_id).where(
                AdminRoleBinding.role == ("super_admin" if identity == "admin" else "customer_user"),
                AdminRoleBinding.active.is_(True),
                AppAccount.active.is_(True),
                AppAccount.must_change_password.is_(False),
            ).order_by(AppAccount.id).limit(1))
        if account is None:
            raise RuntimeError("eligible owner unavailable")
        owner_ids[identity] = account.owner_id
        item = await credential_service.issue(account.owner_id, "MCP 当前源码隔离验收", scopes, valid_days=1)
        issued.append((account.owner_id, item.id))
        return item.key

    async def call(client, name, arguments):
        result = await client.call_tool(name, arguments)
        if not result.is_error:
            return result.structured_content or {}
        text_value = "".join(getattr(item, "text", "") for item in result.content or [])
        try:
            payload = json.loads(text_value)
        except Exception:
            payload = {"error": {"code": "MCP_UNPARSEABLE_ERROR"}}
        return {"_error": payload.get("error", {})}

    async def wait(client, run_id, timeout=180):
        for _ in range(timeout // 2):
            result = await call(client, "ai_get_task", {"run_id": run_id})
            if result.get("status") in {"completed", "failed", "cancelled", "interrupted", "waiting_input"}:
                return result
            await asyncio.sleep(2)
        return {"_error": {"code": "LOCAL_ACCEPTANCE_TIMEOUT"}}

    async def create_session(client, mode):
        result = await call(client, "ai_create_session", {"mode": mode})
        if result.get("session_id"):
            session_ids.add(result["session_id"])
        return result

    async def submit(client, session_id, query, mode, label, *, context=None, case_id=None, case_version=None):
        request = {
            "session_id": session_id,
            "query": query,
            "mode": mode,
            "idempotency_key": f"mcp-runtime-{label}-{secrets.token_hex(5)}",
        }
        if context is not None:
            request["catalog_context"] = context
        if case_id is not None:
            request["case_id"] = case_id
            request["expected_case_version"] = case_version
        result = await call(client, "ai_submit_task", request)
        if result.get("run_id"):
            run_ids.add(result["run_id"])
        return result

    def context(context_id, view, binding, sku_ids, category_id, q=""):
        return {
            "schema_version": "catalog-context.v1",
            "context_id": context_id,
            "context_version": 1,
            "binding": binding,
            "view": view,
            "sku_ids": sku_ids,
            "category_id": category_id,
            "q": q,
            "sort": "name_asc",
            "offset": 0,
            "limit": 20,
            "filters": [],
        }

    async def samples():
        async with engine.connect() as connection:
            linked = (await connection.execute(text("""
                SELECT s.id, p.brand, p.category_id FROM catalog_skus s
                JOIN catalog_products p ON p.id=s.product_id
                WHERE EXISTS (
                    SELECT 1 FROM catalog_document_links l
                    JOIN knowledge_ingest_documents d ON d.id=l.document_id
                    WHERE l.sku_id=s.id AND l.confirmed=1
                      AND l.revision_id=d.published_revision_id
                ) ORDER BY s.id LIMIT 1
            """))).mappings().first()
            unlinked = (await connection.execute(text("""
                SELECT s.id, p.brand, p.category_id FROM catalog_skus s
                JOIN catalog_products p ON p.id=s.product_id
                WHERE NOT EXISTS (
                    SELECT 1 FROM catalog_document_links l
                    JOIN knowledge_ingest_documents d ON d.id=l.document_id
                    WHERE l.sku_id=s.id AND l.confirmed=1
                      AND l.revision_id=d.published_revision_id
                ) ORDER BY s.id LIMIT 1
            """))).mappings().first()
            pair = (await connection.execute(text("""
                SELECT s.id, p.category_id, s.model_code, a.id AS attribute_id,
                       a.key AS attribute_key, a.label AS attribute_label,
                       a.value_type, a.canonical_unit, v.numeric_value, v.text_value,
                       v.boolean_value, v.source_title, v.page_start
                FROM catalog_skus s
                JOIN catalog_products p ON p.id=s.product_id
                JOIN catalog_spec_values v ON v.sku_id=s.id AND v.quality='known'
                JOIN catalog_spec_attributes a ON a.id=v.attribute_id
                    AND a.category_id=p.category_id AND a.comparable=1
                WHERE LENGTH(v.source_title)>0 AND LENGTH(v.source_excerpt)>0
                  AND (LENGTH(v.source_url)>0 OR LENGTH(v.source_document_sha256)>0) AND EXISTS (
                    SELECT 1 FROM catalog_skus other
                    JOIN catalog_products other_product ON other_product.id=other.product_id
                    JOIN catalog_spec_values other_value ON other_value.sku_id=other.id
                        AND other_value.attribute_id=a.id AND other_value.quality='known'
                        AND other_value.source_title IS NOT NULL AND other_value.source_title<>''
                    WHERE other_product.category_id=p.category_id AND other.id<>s.id
                )
                ORDER BY p.category_id, a.display_order, s.id, a.id
            """))).mappings().all()
            reference_pair = []
            for row in pair:
                item = dict(row)
                actual = item.pop({"number": "numeric_value", "text": "text_value", "boolean": "boolean_value"}[item["value_type"]])
                for field in ("numeric_value", "text_value", "boolean_value"):
                    item.pop(field, None)
                if actual is None:
                    continue
                item["expected_value"] = ("是" if actual else "否") if item["value_type"] == "boolean" else f"{actual}{item['canonical_unit'] or ''}"
                reference_pair.append(item)
            comparison_pair = None
            for first in reference_pair:
                second = next((item for item in reference_pair if item["category_id"] == first["category_id"]
                               and item["attribute_id"] == first["attribute_id"] and item["id"] != first["id"]
                               and item["expected_value"] != first["expected_value"]), None)
                if second is not None:
                    comparison_pair = [dict(first), dict(second)]
                    break
            unbound = (await connection.execute(text("""
                SELECT d.id, d.title FROM knowledge_ingest_documents d
                WHERE d.published_revision_id IS NOT NULL
                  AND NOT EXISTS (
                    SELECT 1 FROM catalog_document_links l
                    WHERE l.document_id=d.id AND l.confirmed=1
                      AND l.revision_id=d.published_revision_id
                  ) ORDER BY d.id LIMIT 1
            """))).mappings().first()
            ambiguous = (await connection.execute(text("""
                SELECT p.brand, p.category_id, COUNT(*) AS item_count
                FROM catalog_skus s
                JOIN catalog_products p ON p.id=s.product_id
                GROUP BY p.brand, p.category_id
                HAVING COUNT(*) >= 2
                ORDER BY item_count DESC, p.brand, p.category_id
                LIMIT 1
            """))).mappings().first()
        if linked is None or unlinked is None or comparison_pair is None or unbound is None:
            raise RuntimeError("required catalog samples unavailable")
        if ambiguous is None:
            raise RuntimeError("ambiguous catalog sample unavailable")
        return (dict(linked), dict(unlinked), comparison_pair,
                dict(unbound) if unbound else None, dict(ambiguous))

    async def cleanup():
        for owner_id, identifier in issued:
            try:
                await credential_service.revoke(owner_id, identifier)
            except Exception:
                pass
        async with sessions() as session:
            if run_ids:
                await session.execute(delete(PlatformRunEvent).where(PlatformRunEvent.run_id.in_(run_ids)))
                await session.execute(delete(PlatformMessage).where(PlatformMessage.run_id.in_(run_ids)))
                await session.execute(delete(PlatformRun).where(PlatformRun.id.in_(run_ids)))
            if case_ids:
                await session.execute(delete(CaseEvent).where(CaseEvent.case_id.in_(case_ids)))
                await session.execute(delete(ServiceCase).where(ServiceCase.id.in_(case_ids)))
            for owner_id, idempotency_key in case_commands:
                await session.execute(delete(CaseCommand).where(
                    CaseCommand.owner_id == owner_id,
                    CaseCommand.idempotency_key == idempotency_key,
                ))
            if session_ids:
                await session.execute(delete(PlatformMessage).where(PlatformMessage.session_id.in_(session_ids)))
                await session.execute(delete(PlatformSession).where(PlatformSession.id.in_(session_ids)))
            await session.commit()
        async with sessions() as session:
            active_key = await session.scalar(select(McpApiKey.id).where(McpApiKey.revoked_at.is_(None)))
            active_test_key = await session.scalar(select(McpApiKey.id).where(
                McpApiKey.label == "MCP 当前源码隔离验收",
                McpApiKey.revoked_at.is_(None),
            ))
            remaining_run = await session.scalar(select(PlatformRun.id).where(PlatformRun.id.in_(run_ids))) if run_ids else None
            active_runs_after = await session.scalar(select(text("COUNT(*)")).select_from(PlatformRun).where(
                PlatformRun.status.in_(("queued", "running", "cancelling"))))
            waiting_input_after = await session.scalar(select(text("COUNT(*)")).select_from(PlatformRun).where(
                PlatformRun.status == "waiting_input"))
        REPORT["cleanup"] = {
            "temporary_keys_revoked": active_test_key is None,
            "tracked_records_cleaned": remaining_run is None,
            "active_mcp_key_exists": active_key is not None,
            "active_runs_before": active_runs_before,
            "active_runs_after": active_runs_after,
            "waiting_input_before": waiting_input_before,
            "waiting_input_after": waiting_input_after,
        }

    try:
        admin_key = await issue("admin", [
            "catalog.read", "platform.self.read", "ai.submit", "ai.result.read",
            "ai.knowledge.read", "ai.analytics.read", "ai.service.read",
        ])
        customer_key = await issue("customer", [
            "catalog.read", "platform.self.read", "ai.submit", "ai.result.read",
            "ai.knowledge.read", "ai.analytics.read", "ai.service.read",
        ])
        submit_key = await issue("admin", ["ai.submit"])
        async with sessions() as session:
            active_runs_before = await session.scalar(select(text("COUNT(*)")).select_from(PlatformRun).where(
                PlatformRun.status.in_(("queued", "running", "cancelling"))))
            waiting_input_before = await session.scalar(select(text("COUNT(*)")).select_from(PlatformRun).where(
                PlatformRun.status == "waiting_input"))
        business_snapshot_before = await snapshot_business_data(engine)
        linked, unlinked, pair, unbound, ambiguous = await samples()
        REPORT["samples"] = {
            "linked_sku": linked,
            "unlinked_sku": unlinked,
            "comparison_pair": pair,
            "unbound_document": unbound,
            "ambiguous_filter": ambiguous,
        }
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + admin_key}, trust_env=False, timeout=30) as admin_http:
            async with streamable_http_client(MCP_ENDPOINT, http_client=admin_http) as admin_streams:
                async with ClientSession(*admin_streams) as admin:
                    tools = await admin.list_tools()
                    names = {item.name for item in tools.tools}
                    record("discovery-ai-tools", {"ai_create_session", "ai_submit_task", "ai_get_task", "ai_cancel_task", "ai_submit_input"}.issubset(names), "返回授权 AI 工具", sorted(names))
                    admin_http.headers["Authorization"] = "Bearer " + submit_key
                    submit_tools = await admin.list_tools()
                    admin_http.headers["Authorization"] = "Bearer " + admin_key
                    submit_names = {item.name for item in submit_tools.tools}
                    record("discovery-hidden-service", "ai_create_service_case" not in submit_names and "ai_get_task" not in submit_names, "只有 ai.submit 时隐藏服务和结果工具", sorted(submit_names))

                    linked_session = await create_session(admin, "auto")
                    record("create-session-owner", "session_id" in linked_session, "创建本人 AI 会话", {key: linked_session.get(key) for key in ("session_id", "mode", "version")})
                    linked_submit = await submit(admin, linked_session["session_id"], "请根据当前已确认商品资料概括主要规格，并明确未知项。", "auto", "linked", context=context("ctx_linked_20261222", "product", "pinned", [linked["id"]], linked["category_id"]))
                    linked_run = await wait(admin, linked_submit["run_id"]) if linked_submit.get("run_id") else linked_submit
                    add_model_review_candidate("knowledge-submit-linked", "请根据当前已确认商品资料概括主要规格，并明确未知项。", linked_run, [linked["id"]])
                    record("knowledge-submit-linked", "run_id" in linked_submit, "有资料商品创建任务", {key: linked_submit.get(key) for key in ("run_id", "status")})
                    record("knowledge-linked-terminal", linked_run.get("status") in {"completed", "waiting_input"}, "有资料任务到达终态", {"status": linked_run.get("status"), "answer_kind": (linked_run.get("result") or {}).get("answer_kind")})

                    unlinked_session = await create_session(admin, "auto")
                    unlinked_submit = await submit(admin, unlinked_session["session_id"], "请说明该商品的具体规格；仅使用与该型号绑定的资料。", "auto", "unlinked", context=context("ctx_unlinked_20261222", "product", "pinned", [unlinked["id"]], unlinked["category_id"]))
                    unlinked_run = await wait(admin, unlinked_submit["run_id"]) if unlinked_submit.get("run_id") else unlinked_submit
                    add_model_review_candidate("knowledge-submit-unlinked", "请说明该商品的具体规格；仅使用与该型号绑定的资料。", unlinked_run, [unlinked["id"]])
                    unlinked_context = (unlinked_run.get("result") or {}).get("catalog_context") or {}
                    unlinked_citations = cited_document_ids((unlinked_run.get("result") or {}).get("blocks", []))
                    record("knowledge-submit-unlinked", "run_id" in unlinked_submit, "无资料商品创建任务", {key: unlinked_submit.get(key) for key in ("run_id", "status")})
                    record("knowledge-unlinked-boundary", unlinked_run.get("status") in {"completed", "waiting_input"} and unlinked_context.get("sku_ids") == [unlinked["id"]] and not unlinked_citations, "无资料商品不跨商品引用", {"status": unlinked_run.get("status"), "sku_ids": unlinked_context.get("sku_ids"), "citation_document_ids": sorted(unlinked_citations)})

                    unbound_session = await create_session(admin, "auto")
                    unbound_query = f"请根据未绑定资料《{(unbound or {}).get('title', '未绑定资料')}》回答该商品规格。"
                    unbound_submit = await submit(admin, unbound_session["session_id"], unbound_query, "auto", "unbound", context=context("ctx_unbound_20261222", "product", "pinned", [linked["id"]], linked["category_id"]))
                    unbound_run = await wait(admin, unbound_submit["run_id"]) if unbound_submit.get("run_id") else unbound_submit
                    add_model_review_candidate("knowledge-unbound-document", unbound_query, unbound_run, [linked["id"]])
                    unbound_context = (unbound_run.get("result") or {}).get("catalog_context") or {}
                    unbound_result = unbound_run.get("result") or {}
                    unbound_citations = cited_document_ids(unbound_result.get("blocks", []))
                    unbound_document_id = (unbound or {}).get("id")
                    record("knowledge-unbound-document", unbound_run.get("status") in {"completed", "waiting_input"}
                           and unbound_context.get("sku_ids") == [linked["id"]]
                           and unbound_document_id is not None and unbound_document_id not in unbound_citations,
                           "未绑定文档不得出现在所选商品的引用中", {"status": unbound_run.get("status"), "sku_ids": unbound_context.get("sku_ids"), "unbound_document_id": unbound_document_id, "citation_document_ids": sorted(unbound_citations)})

                    compare_session = await create_session(admin, "auto")
                    compare_ids = [pair[0]["id"], pair[1]["id"]]
                    comparison_question = f"比较这两个商品的{pair[0]['attribute_label']}规格，缺失项标为未知。"
                    compare_submit = await submit(admin, compare_session["session_id"], comparison_question, "auto", "compare", context=context("ctx_compare_20261222", "comparison", "pinned", compare_ids, pair[0]["category_id"]))
                    compare_run = await wait(admin, compare_submit["run_id"]) if compare_submit.get("run_id") else compare_submit
                    add_model_review_candidate("comparison-linked-pair", comparison_question, compare_run, compare_ids)
                    compare_context = (compare_run.get("result") or {}).get("catalog_context") or {}
                    comparison_text = "\n".join(block.get("text", "") for block in (compare_run.get("result") or {}).get("blocks", []) if isinstance(block, dict))
                    comparison_output_valid = compare_run.get("status") == "completed" and all(
                        item["model_code"] + "\n" + item["attribute_label"] + "：" + item["expected_value"] in comparison_text
                        and item["source_title"] in comparison_text for item in pair)
                    record("comparison-linked-pair", "run_id" in compare_submit, "同类商品创建对比任务", {key: compare_submit.get(key) for key in ("run_id", "status")})
                    record("comparison-boundary", compare_run.get("status") in {"completed", "waiting_input"} and set(compare_context.get("sku_ids") or []) == set(compare_ids), "对比范围绑定当前两个 SKU", {"status": compare_run.get("status"), "sku_ids": compare_context.get("sku_ids")})
                    record("comparison-specification-output", comparison_output_valid, "双方型号对应的规格值与实时目录参考一致且附来源", {"attribute": pair[0]["attribute_label"], "reference": pair, "output": comparison_text[:1200]})

                    ambiguous_rows = await call(admin, "catalog_search", {
                        "brand": ambiguous["brand"],
                        "category_id": ambiguous["category_id"],
                        "limit": 3,
                    })
                    ambiguous_session = await create_session(admin, "auto")
                    ambiguous_submit = await submit(admin, ambiguous_session["session_id"], "请给出该设备的具体配置步骤。", "auto", "ambiguous", context=context("ctx_ambiguous_20261222", "catalog", "unbound", [], ambiguous["category_id"], ambiguous["brand"]))
                    ambiguous_run = await wait(admin, ambiguous_submit["run_id"]) if ambiguous_submit.get("run_id") else ambiguous_submit
                    record("ambiguous-product", len(ambiguous_rows.get("items", [])) >= 2 and ambiguous_run.get("status") in {"completed", "waiting_input"}, "品牌歧义提供候选或要求澄清", {"candidate_count": len(ambiguous_rows.get("items", [])), "status": ambiguous_run.get("status")})

                    own = await call(admin, "ai_get_task", {"run_id": linked_submit["run_id"]})
                    admin_http.headers["Authorization"] = "Bearer " + customer_key
                    foreign = await call(admin, "ai_get_task", {"run_id": linked_submit["run_id"]})
                    admin_http.headers["Authorization"] = "Bearer " + admin_key
                    record("result-owner-read", own.get("run_id") == linked_submit["run_id"], "本人读取本人任务", sorted(own.keys()))
                    record("result-foreign-owner", error_code(foreign) == "RESOURCE_NOT_FOUND", "其他 owner 不能读取任务", foreign.get("_error"))
                    admin_http.headers["Authorization"] = "Bearer " + submit_key
                    denied = await call(admin, "ai_submit_task", {"session_id": linked_session["session_id"], "query": "查询商品知识", "mode": "knowledge", "idempotency_key": "mcp-scope-" + secrets.token_hex(4)})
                    service_denied = await call(admin, "ai_create_service_case", {"session_id": linked_session["session_id"], "idempotency_key": "mcp-service-scope-" + secrets.token_hex(4)})
                    result_scope_denied = await call(admin, "ai_get_task", {"run_id": linked_submit["run_id"]})
                    cancel_scope_denied = await call(admin, "ai_cancel_task", {"run_id": linked_submit["run_id"]})
                    admin_http.headers["Authorization"] = "Bearer " + admin_key
                    record("knowledge-scope-denied", error_code(denied) == "MCP_SCOPE_REQUIRED", "缺少知识 scope 时拒绝", denied.get("_error"))
                    record("service-scope-denied", error_code(service_denied) == "MCP_SCOPE_REQUIRED", "缺少客服 scope 时拒绝", service_denied.get("_error"))
                    record("result-scope-denied", error_code(result_scope_denied) == "MCP_SCOPE_REQUIRED", "ai.submit 不能读取 AI 任务结果", result_scope_denied.get("_error"))
                    record("cancel-scope-denied", error_code(cancel_scope_denied) == "MCP_SCOPE_REQUIRED", "ai.submit 不能取消知识任务", cancel_scope_denied.get("_error"))

                    analytics_session = await create_session(admin, "analytics")
                    count_submit = await submit(admin, analytics_session["session_id"], "统计订单记录数", "analytics", "count")
                    count_run = await wait(admin, count_submit["run_id"]) if count_submit.get("run_id") else count_submit
                    record("analytics-count", "run_id" in count_submit, "非金额问数允许提交", {key: count_submit.get(key) for key in ("run_id", "status")})
                    reference = os.environ.get("BACKEND_ACCEPTANCE_ORDER_COUNT_REFERENCE")
                    tables = [block for block in (count_run.get("result") or {}).get("blocks", []) if block.get("type") == "table"]
                    rows = tables[0].get("rows", []) if len(tables) == 1 else []
                    actual = str(next(iter(rows[0].values()))) if len(rows) == 1 and len(rows[0]) == 1 else None
                    record("analytics-count-terminal", count_run.get("status") == "completed" and reference is not None and actual == reference,
                           "非金额问数完成且与独立数仓 COUNT(*) 一致", {"status": count_run.get("status"), "error": count_run.get("error"), "reference_count": reference, "actual_count": actual})
                    money = await submit(admin, analytics_session["session_id"], "统计销售额和客单价", "analytics", "money")
                    record("analytics-money-denied", error_code(money) == "MCP_ANALYTICS_SCOPE_DENIED", "金额问数创建前拒绝", money.get("_error"))
                    auto_money = await submit(admin, linked_session["session_id"], "统计商品销售金额", "auto", "auto-money", context=context("ctx_auto_money_20261222", "product", "pinned", [linked["id"]], linked["category_id"]))
                    record("auto-money-denied", error_code(auto_money) == "MCP_FINANCIAL_SCOPE_DENIED", "auto 路由不能绕过金额边界", auto_money.get("_error"))
                    unsupported = await submit(admin, analytics_session["session_id"], "按季度统计订单数量", "analytics", "unsupported")
                    unsupported_run = await wait(admin, unsupported["run_id"]) if unsupported.get("run_id") else unsupported
                    record("analytics-unsupported-filter", "run_id" in unsupported, "未支持过滤创建受控任务", {key: unsupported.get(key) for key in ("run_id", "status")})
                    record("analytics-unsupported-terminal", unsupported_run.get("status") == "failed" and (unsupported_run.get("error") or {}).get("code") == "SQL_UNSUPPORTED_FILTER", "未支持过滤明确失败", {"status": unsupported_run.get("status"), "error": unsupported_run.get("error")})
                    count_read = await call(admin, "ai_get_task", {"run_id": count_submit["run_id"]})
                    serialized_count = json.dumps(count_read, ensure_ascii=False).lower()
                    record("analytics-result-minimized", "run_id" in count_read and not any(item in serialized_count for item in ("mysql+", "password=", "database_url", "connection_string", "dsn")), "问数结果不泄露内部连接信息", sorted(count_read.keys()))

                    service_session = await create_session(admin, "auto")
                    case_key = "mcp-case-" + secrets.token_hex(5)
                    service_case = await call(admin, "ai_create_service_case", {"session_id": service_session["session_id"], "idempotency_key": case_key})
                    case_ids.add(service_case["case_id"])
                    case_commands.add((owner_ids["admin"], case_key))
                    record("service-case-owner", service_case.get("session_id") == service_session["session_id"] and service_case.get("status") == "open", "客服上下文绑定本人会话", {key: service_case.get(key) for key in ("case_id", "session_id", "version", "status")})
                    no_case = await submit(admin, service_session["session_id"], "我想咨询一下", "service", "no-case")
                    record("service-without-case", error_code(no_case) == "CASE_REQUIRED", "缺少 case_id 时拒绝客服任务", no_case.get("_error"))
                    service_submit = await submit(admin, service_session["session_id"], "我想咨询一下", "auto", "service", case_id=service_case["case_id"], case_version=service_case["version"])
                    service_run = await wait(admin, service_submit["run_id"]) if service_submit.get("run_id") else service_submit
                    interaction = (service_run.get("result") or {}).get("interaction") or {}
                    record("service-waiting-input", service_run.get("status") == "waiting_input" and bool(interaction.get("interaction_id")), "客服任务进入 waiting_input", {"status": service_run.get("status"), "interaction_id_present": bool(interaction.get("interaction_id"))})
                    admin_http.headers["Authorization"] = "Bearer " + submit_key
                    resume_key_denied = await call(admin, "ai_submit_input", {
                        "session_id": service_session["session_id"],
                        "interaction_id": interaction.get("interaction_id"),
                        "interaction_version": interaction.get("interaction_version", 1),
                        "text": "查询物流",
                        "idempotency_key": "mcp-resume-scope-" + secrets.token_hex(5),
                        "case_id": service_case["case_id"],
                        "expected_case_version": (interaction.get("service_case") or {}).get("version", service_case["version"]),
                    })
                    admin_http.headers["Authorization"] = "Bearer " + admin_key
                    record("resume-scope-denied", error_code(resume_key_denied) == "MCP_SCOPE_REQUIRED", "ai.submit 不能续接客服任务", resume_key_denied.get("_error"))
                    continuation = await call(admin, "ai_submit_input", {
                        "session_id": service_session["session_id"],
                        "interaction_id": interaction.get("interaction_id"),
                        "interaction_version": interaction.get("interaction_version", 1),
                        "text": "查询物流",
                        "idempotency_key": "mcp-resume-" + secrets.token_hex(5),
                        "case_id": service_case["case_id"],
                        "expected_case_version": (interaction.get("service_case") or {}).get("version", service_case["version"]),
                    })
                    continuation_run = await wait(admin, continuation["run_id"]) if continuation.get("run_id") else continuation
                    if continuation.get("run_id"):
                        run_ids.add(continuation["run_id"])
                    record("waiting-input-resume", "run_id" in continuation and continuation_run.get("status") in {"completed", "waiting_input"}, "waiting_input 有效续接并消费版本，失败不计通过", {"run_id": continuation.get("run_id"), "status": continuation_run.get("status"), "error": continuation_run.get("error")})
                    record("service-result-minimized", result_is_non_monetary(continuation_run.get("result")), "客服结果不返回财务字段或金额内容", sorted((continuation_run.get("result") or {}).keys()) if isinstance(continuation_run.get("result"), dict) else None)
                    admin_http.headers["Authorization"] = "Bearer " + customer_key
                    cross = await call(admin, "ai_submit_task", {"session_id": service_session["session_id"], "query": "查询物流", "mode": "auto", "case_id": service_case["case_id"], "expected_case_version": service_case["version"], "idempotency_key": "mcp-cross-" + secrets.token_hex(5)})
                    admin_http.headers["Authorization"] = "Bearer " + admin_key
                    record("service-cross-owner", error_code(cross) == "RESOURCE_NOT_FOUND", "其他 owner 不能使用客服上下文", cross.get("_error"))

                    cancel_session = await create_session(admin, "knowledge")
                    cancel_submit = await submit(admin, cancel_session["session_id"], "请基于已发布资料给出一份详细的设备使用说明。", "knowledge", "cancel")
                    cancel_result = await call(admin, "ai_cancel_task", {"run_id": cancel_submit["run_id"]})
                    cancel_final = await wait(admin, cancel_result["run_id"], 60)
                    record("cancel-task", cancel_final.get("status") in {"cancelled", "interrupted", "completed"}, "取消本人任务后必须观察到稳定终态", {"cancel_response": cancel_result.get("status"), "final_status": cancel_final.get("status")})
    except Exception as error:
        REPORT["fatal_error_type"] = type(error).__name__
        REPORT["fatal_errors"] = flatten_errors(error)
    finally:
        REPORT["tracked_run_ids"] = sorted(run_ids)
        await cleanup()
        business_snapshot_after = await snapshot_business_data(engine)
        REPORT["business_data_snapshot"] = {
            "before": business_snapshot_before,
            "after": business_snapshot_after,
            "unchanged": business_snapshot_before is not None and business_snapshot_before == business_snapshot_after,
        }
        REPORT["passed_checks"] = sum(item["status"] == "pass" for item in REPORT["checks"])
        REPORT["failed_checks"] = sum(item["status"] == "fail" for item in REPORT["checks"])
        check_status = {item["id"]: item["status"] for item in REPORT["checks"]}
        contract_mapping = {
            "discovery-ai-submit": ["discovery-ai-tools"],
            "discovery-hidden-service": ["discovery-hidden-service"],
            "create-session-owner": ["create-session-owner"],
            "knowledge-submit-linked": ["knowledge-submit-linked", "knowledge-linked-terminal"],
            "knowledge-submit-unlinked": ["knowledge-submit-unlinked", "knowledge-unlinked-boundary"],
            "knowledge-unbound-document": ["knowledge-unbound-document"],
            "comparison-linked-pair": ["comparison-linked-pair", "comparison-boundary", "comparison-specification-output"],
            "ambiguous-product": ["ambiguous-product"],
            "result-owner-read": ["result-owner-read"],
            "result-foreign-owner": ["result-foreign-owner"],
            "knowledge-scope-denied": ["knowledge-scope-denied"],
            "analytics-count": ["analytics-count", "analytics-count-terminal"],
            "analytics-money-denied": ["analytics-money-denied"],
            "analytics-unsupported-filter": ["analytics-unsupported-filter", "analytics-unsupported-terminal"],
            "analytics-result-minimized": ["analytics-result-minimized"],
            "service-case-owner": ["service-case-owner"],
            "service-without-case": ["service-without-case"],
            "service-cross-owner": ["service-cross-owner"],
            "waiting-input-resume": ["service-waiting-input", "waiting-input-resume", "resume-scope-denied"],
            "cancel-task": ["cancel-task"],
        }
        REPORT["contract_case_results"] = [
            {"case_id": case_id, "check_ids": check_ids,
             "status": "pass" if all(check_status.get(identifier) == "pass" for identifier in check_ids) else "fail"}
            for case_id, check_ids in contract_mapping.items()
        ]
        REPORT["contract_cases_passed"] = sum(item["status"] == "pass" for item in REPORT["contract_case_results"])
        REPORT["contract_cases_failed"] = sum(item["status"] == "fail" for item in REPORT["contract_case_results"])
        model_candidates = [item for item in REPORT["model_review_candidates"] if item["model_review_required"]]
        measured_metrics = [item["runtime_metrics"] for item in model_candidates if "model_calls" in item["runtime_metrics"]]
        REPORT["model_usage"] = {
            "candidate_task_count": len(model_candidates),
            "measured_task_count": len(measured_metrics),
            "model_calls": sum(item["model_calls"] for item in measured_metrics),
            "execution_ms_total": round(sum(item["execution_ms"] for item in measured_metrics if isinstance(item.get("execution_ms"), (int, float))), 2),
            "per_task": [{"case_id": item["case_id"], "run_id": item["run_id"], **item["runtime_metrics"]} for item in model_candidates],
        }
        REPORT["passed"] = (REPORT["failed_checks"] == 0 and REPORT["contract_cases_failed"] == 0
                            and "fatal_error_type" not in REPORT)
        REPORT["observed_until"] = datetime.now(UTC).isoformat()
        await engine.dispose()
        print(json.dumps(REPORT, ensure_ascii=False))


asyncio.run(run())
