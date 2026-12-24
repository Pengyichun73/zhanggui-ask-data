import asyncio
import hashlib
import json
from pathlib import Path
import time


def source_digest(root):
    digest = hashlib.sha256()
    for source in sorted(root.rglob("*.py")):
        digest.update(source.relative_to(root).as_posix().encode())
        digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


async def probe(inputs):
    import httpx
    from sqlalchemy import text
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_analytics_engines, create_customer_engine, create_database_engine
    from zhanggui.mcp.prompts import PROMPTS
    from zhanggui.mcp.resources import RESOURCES
    from zhanggui.mcp.tools import TOOLS

    settings = load_settings()
    report = {"schema_version": "backend-runtime-probe.v1", "checks": [], "samples": {},
              "http_operations": [], "source_sha256": source_digest(Path("/app/backend/src")),
              "model_requests": {"llm": 0, "embedding": 0, "reranker": 0},
              "business_mutations": [], "real_identity_verified": False,
              "transport_note": "本机内部 HTTP；不替代公网 Secure Cookie 浏览器验收。"}

    def check(identifier, status, **details):
        report["checks"].append({"id": identifier, "status": status, **details})

    flags = ["app_auth_enabled", "app_auth_require_gateway", "app_auth_cookie_secure", "mcp_enabled",
             "mcp_key_management_enabled", "admin_governance_enabled", "admin_ai_mutations_enabled",
             "catalog_copilot_enabled", "catalog_management_enabled", "catalog_media_enabled",
             "knowledge_ingest_enabled", "knowledge_uploads_enabled", "knowledge_recovery_enabled",
             "knowledge_governance_read_enabled", "knowledge_native_bm25_enabled", "cache_enabled", "cache_backend"]
    report["settings"] = {flag: getattr(settings, flag) for flag in flags}
    report["environment"] = settings.environment
    report["protocol_catalog"] = {"tools": [item.name for item in TOOLS],
                                  "resources": [item.uri for item in RESOURCES],
                                  "prompts": [item.name for item in PROMPTS]}
    engines = {"platform": create_database_engine(settings), **create_analytics_engines(settings),
               "customer": create_customer_engine(settings)}
    tables = ["catalog_categories", "catalog_products", "catalog_skus", "catalog_spec_attributes",
              "catalog_spec_values", "catalog_document_links", "knowledge_ingest_documents", "knowledge_ingest_revisions"]

    async def snapshot(connection, excluded=None):
        values = {}
        for table in tables:
            rows = (await connection.execute(text("SELECT * FROM `" + table + "`"))).mappings().all()
            if excluded:
                rows = [row for row in rows if row.get("id") not in excluded.get(table, set())]
            encoded = sorted(json.dumps(dict(row), ensure_ascii=False, sort_keys=True, default=str) for row in rows)
            values[table] = {"rows": len(rows), "sha256": hashlib.sha256("\n".join(encoded).encode()).hexdigest()}
        return values

    before = None
    try:
        for name, engine in engines.items():
            if engine is None:
                check("dependency.database." + name, "blocked", reason="not_configured")
                continue
            try:
                async with asyncio.timeout(15), engine.connect() as connection:
                    value = await connection.scalar(text("SELECT 1"))
                    check("dependency.database." + name, "passed" if value == 1 else "failed")
                    if name != "platform":
                        continue
                    before = await snapshot(connection)
                    report["database_tables"] = sorted((await connection.execute(text(
                        "SELECT TABLE_NAME FROM information_schema.TABLES WHERE TABLE_SCHEMA=DATABASE()"
                    ))).scalars().all())
                    avatar_fields = (await connection.execute(text(
                        "SELECT COLUMN_NAME FROM information_schema.COLUMNS WHERE TABLE_SCHEMA=DATABASE() "
                        "AND TABLE_NAME='app_accounts' AND COLUMN_NAME IN "
                        "('avatar_preset','avatar_object_key','avatar_updated_at')"
                    ))).scalars().all()
                    check("schema.avatar", "passed" if len(avatar_fields) == 3 else "failed", fields=list(avatar_fields))
                    check("schema.mcp_audit", "passed" if "mcp_audit_logs" in report["database_tables"] else "failed")
                    report["samples"]["categories"] = [dict(row) for row in (await connection.execute(text(
                        "SELECT id,name FROM catalog_categories ORDER BY id LIMIT 20"
                    ))).mappings()]
                    report["samples"]["linked_skus"] = [dict(row) for row in (await connection.execute(text(
                        "SELECT s.id,s.model_code,p.brand,p.category_id,l.document_id,l.revision_id "
                        "FROM catalog_skus s JOIN catalog_products p ON p.id=s.product_id "
                        "JOIN catalog_document_links l ON l.sku_id=s.id "
                        "JOIN knowledge_ingest_documents d ON d.id=l.document_id "
                        "JOIN knowledge_ingest_revisions r ON r.id=d.published_revision_id "
                        "WHERE l.confirmed=1 AND l.revision_id=d.published_revision_id AND r.status='published' "
                        "ORDER BY p.category_id,p.brand,s.id LIMIT 16"
                    ))).mappings()]
                    report["samples"]["comparable_pairs"] = [dict(row) for row in (await connection.execute(text(
                        "SELECT a.sku_id AS first_sku,b.sku_id AS second_sku,t.id AS attribute_id,t.label "
                        "FROM catalog_spec_values a JOIN catalog_spec_values b ON b.attribute_id=a.attribute_id "
                        "AND a.sku_id<b.sku_id JOIN catalog_spec_attributes t ON t.id=a.attribute_id "
                        "WHERE t.comparable=1 AND a.quality='known' AND b.quality='known' "
                        "ORDER BY a.sku_id,b.sku_id,t.id LIMIT 8"
                    ))).mappings()]
            except Exception as error:
                check("dependency.database." + name + ".inspection", "blocked", error_type=type(error).__name__)

        async def blocking_check(identifier, action):
            try:
                async with asyncio.timeout(15):
                    result = await asyncio.to_thread(action)
                check(identifier, "passed", result=result)
            except Exception as error:
                check(identifier, "blocked", error_type=type(error).__name__)

        def milvus_read():
            from pymilvus import MilvusClient
            client = MilvusClient(uri=settings.milvus_uri, timeout=8)
            try:
                collections = client.list_collections(timeout=8)
                required = {settings.knowledge_ingest_collection, settings.milvus_column_collection, settings.milvus_metric_collection}
                if not required.issubset(collections):
                    raise RuntimeError("required_vector_collection_missing")
                return {"collections": collections}
            finally:
                client.close()

        def minio_read():
            from zhanggui.catalog.media import minio_client
            exists = minio_client(settings).bucket_exists(settings.catalog_minio_bucket)
            if not exists:
                raise RuntimeError("catalog_bucket_missing")
            return {"catalog_bucket_exists": exists}

        await blocking_check("dependency.milvus", milvus_read)
        await blocking_check("dependency.minio", minio_read)
        try:
            from urllib.parse import quote
            async with httpx.AsyncClient(timeout=12, trust_env=False) as search:
                health = await search.get(settings.elasticsearch_url + "/_cluster/health", params={"wait_for_status": "yellow", "timeout": "5s"})
                health.raise_for_status()
                state = health.json()
                count = await search.get(settings.elasticsearch_url + "/" + quote(settings.elasticsearch_value_index, safe="") + "/_count")
                count.raise_for_status()
                check("dependency.elasticsearch", "passed" if state.get("status") in {"green", "yellow"} and not state.get("timed_out") else "failed",
                      cluster_status=state.get("status"), indexed_values=count.json().get("count"))
        except Exception as error:
            check("dependency.elasticsearch", "blocked", error_type=type(error).__name__)
        if settings.cache_enabled and settings.cache_backend == "redis" and settings.redis_url:
            try:
                from redis.asyncio import Redis
                redis = Redis.from_url(settings.redis_url.get_secret_value(), socket_connect_timeout=5, socket_timeout=5)
                try:
                    check("dependency.redis", "passed" if await redis.ping() else "failed")
                finally:
                    await redis.aclose()
            except Exception as error:
                check("dependency.redis", "blocked", error_type=type(error).__name__)
        else:
            check("dependency.redis", "excluded", reason="redis_not_configured_or_enabled")

        headers = {"origin": settings.app_auth_origins.split(",")[0].strip()}
        if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
            headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(),
                            "x-zhanggui-subject": "backend-acceptance-local"})
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=20, trust_env=False) as client:
            health = await client.get("/healthz")
            check("http.health", "passed" if health.status_code == 200 else "failed", http_status=health.status_code)
            schema = await client.get("/openapi.json")
            if schema.status_code == 200:
                report["openapi"] = schema.json()
                report["http_operations"] = sorted(method.upper() + " " + path for path, operation in schema.json()["paths"].items()
                                                   for method in operation if method in {"get", "head", "post", "put", "patch", "delete"})
                check("http.openapi", "passed", operation_count=len(report["http_operations"]))
            else:
                check("http.openapi", "failed", http_status=schema.status_code)
            anonymous = await client.get("/api/v1/auth/me")
            check("http.anonymous_denied", "passed" if settings.app_auth_enabled and anonymous.status_code == 401 else "failed",
                  http_status=anonymous.status_code)
            username, password = inputs.get("username"), inputs.get("password")
            if not settings.app_auth_enabled:
                check("http.real_login", "blocked", reason="application_auth_disabled")
            else:
                authentication = await establish_acceptance_session(client, inputs)
                report["authentication"] = authentication
                check("http.real_login", "passed" if authentication["authenticated"] else "blocked",
                      http_status=authentication["http_status"], source=authentication.get("source"), reason=authentication.get("reason"))
                if authentication["authenticated"]:
                    try:
                        identity = await client.get("/api/v1/auth/me")
                        user = identity.json().get("user", {})
                        report["real_identity_verified"] = identity.status_code == 200 and user.get("username") == authentication["username"]
                        report["identity"] = {key: user.get(key) for key in ["id", "roles", "permissions", "must_change_password"]}
                        check("http.identity", "passed" if report["real_identity_verified"] else "failed")
                        for path in ["/api/v1/catalog/categories", "/api/v1/catalog/skus?limit=2",
                                     "/api/v1/knowledge/documents", "/api/v1/sessions", "/api/v1/runs",
                                     "/api/v1/mcp/status", "/api/v1/mcp/tools"]:
                            response = await client.get(path)
                            check("http.read." + path.split("?")[0], "passed" if response.status_code == 200 else "failed",
                                  http_status=response.status_code)
                        invalid = await client.get("/api/v1/catalog/skus?limit=0")
                        check("http.invalid_catalog_limit", "passed" if invalid.status_code == 422 else "failed", http_status=invalid.status_code)
                        if inputs.get("stage_b"):
                            if not report["real_identity_verified"]:
                                check("B.identity", "blocked", reason="real_application_identity_required")
                            else:
                                stage_b = await accept_stage_b(client)
                                report["stage_b"] = stage_b
                                report["checks"].extend(stage_b["checks"])
                                report["business_mutations"].extend(stage_b["mutations"])
                        if inputs.get("service_readback"):
                            if not report["real_identity_verified"]:
                                check("service.readback.identity", "blocked", reason="real_application_identity_required")
                            else:
                                try:
                                    service_readback = await read_service_evidence()
                                    report["service_readback"] = service_readback
                                    report["checks"].extend(service_readback["checks"])
                                except Exception as error:
                                    check("service.readback", "blocked", error_type=type(error).__name__)
                        if inputs.get("foundation_readonly"):
                            if not report["real_identity_verified"]:
                                check("foundation.identity", "blocked", reason="real_application_identity_required")
                            else:
                                foundation = await accept_foundation(client)
                                report["foundation_readonly"] = foundation
                                report["checks"].extend(foundation["checks"])
                        if inputs.get("account_lifecycle"):
                            if not report["real_identity_verified"]:
                                check("M1.identity", "blocked", reason="real_application_identity_required")
                            else:
                                lifecycle = await accept_accounts(client)
                                report["account_lifecycle"] = lifecycle
                                report["checks"].extend(lifecycle["checks"])
                                report["business_mutations"].extend(lifecycle["mutations"])
                    finally:
                        if inputs.get("end_session"):
                            logout = await client.post("/api/v1/auth/logout")
                            check("http.logout", "passed" if logout.status_code == 200 else "failed", http_status=logout.status_code)
                            if logout.status_code == 200:
                                remove_session_record()
                        else:
                            report["application_session_retained"] = True
                        client.headers.pop("cookie", None)
        if engines["platform"] is not None and before is not None:
            excluded = {"catalog_products": set(), "catalog_skus": set()}
            for mutation in report["business_mutations"]:
                if mutation.get("type") == "catalog_product":
                    excluded["catalog_products"].add(mutation["id"])
                    excluded["catalog_skus"].add(mutation["sku_id"])
            async with engines["platform"].connect() as connection:
                after = await snapshot(connection, excluded)
            report["business_snapshot"] = {"before": before, "after": after, "unchanged": before == after}
            report["business_snapshot"]["excluded_new_demo_ids"] = {key: sorted(value) for key, value in excluded.items() if value}
            check("data.existing_business_unchanged", "passed" if before == after else "failed")
    except Exception as error:
        check("probe.unhandled", "blocked", error_type=type(error).__name__)
    finally:
        for engine in engines.values():
            if engine is not None:
                await engine.dispose()
    print("BACKEND_ACCEPTANCE_RESULT=" + json.dumps(report, ensure_ascii=False, default=str))
