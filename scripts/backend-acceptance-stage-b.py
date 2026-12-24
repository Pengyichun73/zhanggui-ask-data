import asyncio
import hashlib
import json
import secrets
import time
import uuid

import httpx


def acceptance_sse_packets(body):
    packets = []
    for chunk in body.replace("\r\n", "\n").split("\n\n"):
        data = [line[5:].lstrip() for line in chunk.splitlines() if line.startswith("data:")]
        identifiers = [line[3:].strip() for line in chunk.splitlines() if line.startswith("id:")]
        if data:
            packet = json.loads("\n".join(data))
            if len(identifiers) != 1 or int(identifiers[0]) != packet["sequence"]:
                raise ValueError("event_id_sequence_mismatch")
            packets.append(packet)
    return packets


async def accept_stage_b(admin):
    from sqlalchemy import select, text
    from zhanggui.auth.middleware import COOKIE
    from zhanggui.auth.models import AppAccount
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_database_engine
    from zhanggui.storage.models import PlatformRun
    from zhanggui.unified.models import CaseCommand

    settings = load_settings()
    engine = create_database_engine(settings)
    report = {"scope": "real_http_stage_b", "status": "running", "checks": [], "requests": [],
              "mutations": [], "module_results": {module: "pending" for module in ("M2", "M6", "M8", "M10")},
              "model_requests_attempted": 0, "public_deployment_executed": False, "product_images_modified": False}
    suffix = uuid.uuid4().hex[:20]
    demo = httpx.AsyncClient(base_url=str(admin.base_url), timeout=30, trust_env=False,
                            headers={key: value for key, value in admin.headers.items() if key.lower() != "cookie"})
    account_id = None
    sku_id = None
    sessions = []
    runs = []
    cases = []
    proposals = []
    proposal_keys = []
    run_keys = []
    case_keys = []
    owner_id = None
    account_key = "accept_b_" + suffix
    active_module = "B"
    account_creation_attempted = False
    product_creation_attempted = False

    def check(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})
        if not condition:
            raise AssertionError(identifier)

    async def request(client, identifier, method, path, expected=200, **kwargs):
        response = await client.request(method, path, **kwargs)
        report["requests"].append({"id": identifier, "method": method, "path": path.split("?")[0],
                                   "http_status": response.status_code})
        if response.status_code >= 400:
            try:
                error = response.json().get("error", {})
                code = error.get("code") if isinstance(error, dict) else None
                if isinstance(code, str) and code.isascii() and code.replace("_", "").isalnum() and len(code) <= 128:
                    report["requests"][-1]["error_code"] = code
            except (ValueError, AttributeError):
                pass
        check(identifier, response.status_code == expected, http_status=response.status_code, expected_status=expected)
        return response

    async def get(identifier, path, **kwargs):
        return (await request(admin, identifier, "GET", path, **kwargs)).json()

    async def wait(run_id):
        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            current = await get("M6.poll", "/api/v1/runs/" + run_id)
            if current["status"] in {"completed", "failed", "cancelled", "interrupted", "waiting_input"}:
                return current
            await asyncio.sleep(1)
        raise TimeoutError("stage_b_task")

    async def update(label, version, name, expected=200):
        payload = {**product, "idempotency_key": "accept_b_" + label + "_" + suffix,
                   "expected_version": version, "name": name}
        payload.pop("category_id")
        return (await request(admin, "M2.update." + label, "PUT", "/api/v1/catalog/admin/skus/" + sku_id,
                              expected, json=payload, headers={"x-catalog-intent": "catalog-admin.v1"})).json()

    async def proposal(label):
        report["model_requests_attempted"] += 1
        key = "accept_b_prop_" + hashlib.sha256(label.encode()).hexdigest()[:12] + "_" + suffix
        proposal_keys.append(key)
        value = (await request(admin, "M8.propose." + label, "POST", "/api/v1/admin/ai/proposals",
                               json={"idempotency_key": key,
                                     "command_type": "catalog.variant_label.set", "variant_label": "验收演示" + label,
                                     "sku_ids": [sku_id]}, headers={"x-catalog-intent": "catalog-admin.v1"})).json()
        proposals.append(value["id"])
        report["mutations"].append({"type": "ai_proposal", "id": value["id"], "sku_id": sku_id,
                                    "retention": "retained_demo_audit"})
        return value

    async def resolve(value, action, label, expected=200, **overrides):
        payload = {"idempotency_key": "accept_b_resolve_" + label + "_" + suffix,
                   "expected_version": value["version"], "preview_hash": value["preview_hash"], "reviewed": True,
                   **overrides}
        return (await request(admin, "M8.resolve." + label, "POST",
                              "/api/v1/admin/ai/proposals/" + value["id"] + "/" + action, expected,
                              json=payload, headers={"x-catalog-intent": "catalog-admin.v1"})).json()

    try:
        identity = await get("B.identity", "/api/v1/auth/me")
        check("B.super_admin", "super_admin" in identity["user"]["roles"] and not identity["user"]["must_change_password"])
        async with engine.connect() as connection:
            owner_id = await connection.scalar(select(AppAccount.owner_id).where(AppAccount.id == identity["user"]["id"]))
        check("B.owner_reference", bool(owner_id))
        password = secrets.token_urlsafe(24)
        account_creation_attempted = True
        account = (await request(admin, "B.demo.create", "POST", "/api/v1/admin/accounts",
                                 json={"username": account_key, "display_name": "验收演示 B " + suffix,
                                       "password": password, "roles": ["customer_user"]})).json()
        account_id = account["id"]
        account_mutation = {"type": "app_account", "id": account_id, "username": account_key,
                            "active_after_cleanup": None, "retention": "retained_inactive_demo"}
        report["mutations"].append(account_mutation)
        login = await request(demo, "B.demo.login", "POST", "/api/v1/auth/login",
                              json={"username": account_key, "password": password})
        demo.headers["cookie"] = COOKIE + "=" + login.cookies[COOKIE]
        changed = secrets.token_urlsafe(24)
        await request(demo, "B.demo.password", "POST", "/api/v1/auth/password",
                      json={"old_password": password, "new_password": changed})
        demo.headers.pop("cookie", None)
        demo.cookies.clear()
        login = await request(demo, "B.demo.relogin", "POST", "/api/v1/auth/login",
                              json={"username": account_key, "password": changed})
        demo.headers["cookie"] = COOKIE + "=" + login.cookies[COOKIE]
        active_module = "M2"
        categories = await get("M2.categories", "/api/v1/catalog/categories")
        check("M2.category_available", bool(categories["items"]))
        product = {"idempotency_key": "accept_b_create_" + suffix, "category_id": categories["items"][0]["id"],
                   "name": "验收演示商品 " + suffix, "brand": "后端验收演示", "model_code": "ACCEPT-" + suffix,
                   "description": "仅用于后端验收，不属于真实品牌资料。", "source_title": "后端验收演示",
                   "source_note": "人工构造的演示记录，不作为知识问答事实来源。"}
        product_creation_attempted = True
        created = (await request(admin, "M2.create", "POST", "/api/v1/catalog/admin/products", json=product,
                                 headers={"x-catalog-intent": "catalog-admin.v1"})).json()
        sku_id = created["sku_id"]
        async with engine.connect() as connection:
            product_id = await connection.scalar(text("SELECT product_id FROM catalog_skus WHERE id=:sku"), {"sku": sku_id})
        check("M2.created_reference", bool(product_id))
        report["mutations"].append({"type": "catalog_product", "id": product_id, "sku_id": sku_id,
                                    "retention": "retained_labeled_demo", "knowledge_source": False})
        duplicate = (await request(admin, "M2.create.idempotent", "POST", "/api/v1/catalog/admin/products", json=product,
                                   headers={"x-catalog-intent": "catalog-admin.v1"})).json()
        check("M2.same_sku", duplicate == created)
        await request(demo, "M2.customer_write_denied", "POST", "/api/v1/catalog/admin/products", 403, json=product,
                      headers={"x-catalog-intent": "catalog-admin.v1"})
        await request(admin, "M2.invalid_payload", "POST", "/api/v1/catalog/admin/products", 422,
                      json={**product, "category_id": "!"}, headers={"x-catalog-intent": "catalog-admin.v1"})
        before = await get("M2.warm_detail", "/api/v1/catalog/skus/" + sku_id)
        changed_name = product["name"] + " 已编辑"
        updated = await update("valid", created["catalog_version"], changed_name)
        after = await get("M2.read_after_write", "/api/v1/catalog/skus/" + sku_id)
        check("M2.cache_invalidated", after["name"] == changed_name and after["catalog_version"] == updated["catalog_version"])
        await update("stale", created["catalog_version"], product["name"], 409)
        async with engine.connect() as connection:
            row = (await connection.execute(text("SELECT p.name,s.catalog_version FROM catalog_skus s "
                   "JOIN catalog_products p ON p.id=s.product_id WHERE s.id=:sku"), {"sku": sku_id})).mappings().one()
        check("M2.write_reference", row["name"] == changed_name and row["catalog_version"] == after["catalog_version"])
        active_module = "M8"
        await request(demo, "M8.customer_audit_denied", "GET", "/api/v1/admin/audit-logs", 403)
        await request(demo, "M8.customer_proposal_denied", "POST", "/api/v1/admin/ai/proposals", 403,
                      json={"idempotency_key": "denied_" + suffix, "command_type": "catalog.variant_label.set",
                            "variant_label": "验收", "sku_ids": [sku_id]})
        access = await get("M8.proposal_access", "/api/v1/admin/ai/proposals/access")
        if access.get("can_confirm") and access.get("can_propose"):
            value = await proposal("确认")
            unchanged = await get("M8.before_confirmation", "/api/v1/catalog/skus/" + sku_id)
            check("M8.no_premature_write", unchanged["variant_label"] == before["variant_label"])
            await resolve(value, "confirm", "wrong_version", 409, expected_version=value["version"] + 1)
            confirmed = await resolve(value, "confirm", "confirm")
            repeated = await resolve(value, "confirm", "confirm")
            check("M8.confirm_idempotent", repeated == confirmed and confirmed["status"] == "confirmed")
            result = await get("M8.confirmed_readback", "/api/v1/catalog/skus/" + sku_id)
            check("M8.confirmed_effect", result["variant_label"] == value["changes"][0]["after"])
            rejected_value = await proposal("拒绝")
            rejected = await resolve(rejected_value, "reject", "reject")
            check("M8.rejected", rejected["status"] == "rejected")
            conflict = await proposal("冲突")
            await update("conflict", result["catalog_version"], changed_name + " 冲突检查")
            conflicted = await resolve(conflict, "confirm", "conflict")
            check("M8.target_conflict", conflicted["status"] == "conflicted" and not conflicted["result"]["changed"])
        else:
            report["checks"].append({"id": "M8.proposals", "status": "blocked", "reason": "feature_disabled_or_permission_missing"})
            if not access.get("enabled"):
                await request(admin, "M8.disabled_proposal_denied", "POST", "/api/v1/admin/ai/proposals", 404,
                              json={"idempotency_key": "accept_b_disabled_" + suffix,
                                    "command_type": "catalog.variant_label.set", "variant_label": "验收演示",
                                    "sku_ids": [sku_id]}, headers={"x-catalog-intent": "catalog-admin.v1"})
        active_module = "M6"
        session = (await request(admin, "M6.create_session", "POST", "/api/v1/sessions", json={"mode": "auto"})).json()
        session_id = session["session_id"]
        sessions.append(session_id)
        report["mutations"].append({"type": "platform_session", "id": session_id, "retention": "retained_demo_terminal_tasks"})
        await request(demo, "M6.cross_owner_session", "GET", "/api/v1/sessions/" + session_id, 404)
        case_keys.append("accept_b_case_" + suffix)
        case = (await request(admin, "M6.case", "POST", "/api/v1/service-cases",
                              json={"session_id": session_id, "idempotency_key": "accept_b_case_" + suffix})).json()
        cases.append(case["case_id"])
        payload = {"query": "我想咨询一下", "mode": "auto", "idempotency_key": "accept_b_run_" + suffix,
                   "case_id": case["case_id"], "expected_case_version": case["version"]}
        run_keys.append((payload["idempotency_key"], session_id))
        submitted = (await request(admin, "M6.submit", "POST", "/api/v1/sessions/" + session_id + "/runs", json=payload)).json()
        runs.append(submitted["run_id"])
        duplicate = (await request(admin, "M6.submit_repeat", "POST", "/api/v1/sessions/" + session_id + "/runs", json=payload)).json()
        check("M6.idempotent_run", duplicate["run_id"] == submitted["run_id"])
        current = await wait(submitted["run_id"])
        check("M6.waiting_input", current["status"] == "waiting_input")
        await request(demo, "M6.cross_owner_run", "GET", "/api/v1/runs/" + submitted["run_id"], 404)
        await request(demo, "M6.cross_owner_events", "GET", "/api/v1/runs/" + submitted["run_id"] + "/events", 404)
        await request(admin, "M6.bad_event_cursor", "GET", "/api/v1/runs/" + submitted["run_id"] + "/events", 400,
                      headers={"Last-Event-ID": "invalid"})
        events = await request(admin, "M6.events", "GET", "/api/v1/runs/" + submitted["run_id"] + "/events")
        packets = acceptance_sse_packets(events.text)
        check("M6.event_order", bool(packets) and [item["sequence"] for item in packets] == sorted(set(item["sequence"] for item in packets))
              and all(item["run_id"] == submitted["run_id"] for item in packets))
        cursor = packets[len(packets) // 2]["sequence"]
        resumed = await request(admin, "M6.event_resume", "GET", "/api/v1/runs/" + submitted["run_id"] + "/events",
                                headers={"Last-Event-ID": str(cursor)})
        check("M6.event_resume_exact", acceptance_sse_packets(resumed.text) == [item for item in packets if item["sequence"] > cursor])
        interaction = current["result"]["interaction"]
        continuation_payload = {"interaction_id": interaction["interaction_id"], "interaction_version": interaction["interaction_version"],
                                "text": "查询物流", "idempotency_key": "accept_b_input_" + suffix,
                                "case_id": case["case_id"], "expected_case_version": interaction["service_case"]["version"]}
        run_keys.append((continuation_payload["idempotency_key"], session_id))
        continuation = (await request(admin, "M6.continue", "POST", "/api/v1/sessions/" + session_id + "/inputs",
                                      json=continuation_payload)).json()
        runs.append(continuation["run_id"])
        repeated = (await request(admin, "M6.continue_repeat", "POST", "/api/v1/sessions/" + session_id + "/inputs",
                                  json=continuation_payload)).json()
        check("M6.continue_idempotent", repeated["run_id"] == continuation["run_id"])
        await request(demo, "M6.cross_owner_cancel", "POST", "/api/v1/runs/" + continuation["run_id"] + "/cancel", 404)
        await request(demo, "M6.cross_owner_messages", "GET", "/api/v1/sessions/" + session_id + "/messages", 404)
        continued = await wait(continuation["run_id"])
        check("M6.continuation_result", continued["status"] in {"completed", "waiting_input"})
        if continued["status"] == "waiting_input":
            pending = continued["result"]["interaction"]
            abandon = {"interaction_id": pending["interaction_id"], "interaction_version": pending["interaction_version"]}
            await request(admin, "M6.abandon", "POST", "/api/v1/sessions/" + session_id + "/inputs/" + pending["interaction_id"] + "/abandon", json=abandon)
            ended = await get("M6.abandon_readback", "/api/v1/runs/" + continuation["run_id"])
            check("M6.abandon_terminal", ended["status"] in {"cancelled", "interrupted"})
        await request(admin, "M6.cancel", "POST", "/api/v1/runs/" + continuation["run_id"] + "/cancel")
        final = await wait(continuation["run_id"])
        check("M6.cancel_stable_terminal", final["status"] in {"completed", "cancelled", "interrupted"})
        active_module = "M10"
        await request(demo, "M10.authenticated_missing", "GET", "/api/v1/catalog/images/" + uuid.uuid4().hex, 404)
        async with engine.connect() as connection:
            cover = (await connection.execute(text("SELECT i.id,i.sku_id,i.sha256 FROM catalog_images i "
                "JOIN catalog_galleries g ON g.sku_id=i.sku_id AND g.default_image_id=i.id ORDER BY i.id LIMIT 1"))).mappings().first()
        if cover:
            path = "/media/catalog/skus/" + cover["sku_id"] + "/cover"
            params = {"v": cover["sha256"][:8]}
            response = await request(admin, "M10.cover", "GET", path, params=params)
            check("M10.cover_bytes", hashlib.sha256(response.content).hexdigest() == cover["sha256"]
                  and response.headers.get("content-type", "").startswith("image/webp"))
            check("M10.cover_private", "private" in response.headers.get("cache-control", "")
                  and response.headers.get("x-content-type-options") == "nosniff"
                  and response.headers.get("etag") == '"' + cover["sha256"] + '"')
            await request(admin, "M10.cover_not_modified", "GET", path, 304, params=params,
                          headers={"If-None-Match": response.headers["etag"]})
            wrong_version = "00000000" if params["v"] != "00000000" else "11111111"
            await request(admin, "M10.cover_stale_version", "GET", path, 404, params={"v": wrong_version})
            async with httpx.AsyncClient(base_url=str(admin.base_url), timeout=20, trust_env=False,
                    headers={key: value for key, value in admin.headers.items() if key.lower() != "cookie"}) as anonymous:
                await request(anonymous, "M10.anonymous_denied", "GET", path, 401, params=params)
        else:
            report["checks"].append({"id": "M10.cover", "status": "blocked", "reason": "no_existing_default_cover"})
        report["checks"].append({"id": "M10.figure", "status": "blocked",
                                  "reason": "requires_current_published_figure_with_owner_authorized_run_evidence"})
    except Exception as error:
        details = {"id": active_module + ".execution", "status": "failed", "error_type": type(error).__name__,
                   "last_request_id": report["requests"][-1]["id"] if report["requests"] else None}
        if isinstance(error, KeyError) and error.args and isinstance(error.args[0], str):
            field = error.args[0]
            if field.isascii() and field.isidentifier() and len(field) <= 64:
                details["missing_response_field"] = field
        report["checks"].append(details)
    finally:
        if account_creation_attempted and account_id is None:
            try:
                offset = 0
                while True:
                    page = await get("B.cleanup.reconcile_account", "/api/v1/admin/accounts", params={"offset": offset})
                    matches = [item for item in page["items"] if item["username"] == account_key]
                    if matches:
                        check("B.cleanup.demo_identity", len(matches) == 1 and matches[0]["display_name"] == "验收演示 B " + suffix)
                        account_id = matches[0]["id"]
                        account_mutation = {"type": "app_account", "id": account_id, "username": account_key,
                                            "active_after_cleanup": None, "retention": "retained_inactive_demo"}
                        report["mutations"].append(account_mutation)
                        break
                    if not page.get("more"):
                        break
                    offset += 20
                    if offset > 100000:
                        raise RuntimeError("account_reconciliation_limit")
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.account_reconcile", "status": "failed", "username": account_key,
                                          "error_type": type(error).__name__, "manual_cleanup_required": True})
        if product_creation_attempted and not any(item["type"] == "catalog_product" for item in report["mutations"]):
            try:
                receipt = await get("B.cleanup.reconcile_product", "/api/v1/catalog/admin/commands/accept_b_create_" + suffix)
                if receipt.get("found"):
                    sku_id = receipt["result"]["sku_id"]
                    async with engine.connect() as connection:
                        product_id = await connection.scalar(text("SELECT product_id FROM catalog_skus WHERE id=:sku"), {"sku": sku_id})
                    report["mutations"].append({"type": "catalog_product", "id": product_id, "sku_id": sku_id,
                                                "retention": "retained_labeled_demo", "knowledge_source": False})
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.product_reconcile", "status": "failed", "error_type": type(error).__name__,
                                          "command_key": "accept_b_create_" + suffix, "manual_cleanup_required": True})
        for key in proposal_keys:
            try:
                receipt = await get("B.cleanup.proposal_receipt", "/api/v1/admin/ai/proposals", params={"key": key})
                value = receipt.get("proposal")
                if receipt.get("found") and value and value["id"] not in proposals:
                    proposals.append(value["id"])
                    report["mutations"].append({"type": "ai_proposal", "id": value["id"], "sku_id": sku_id,
                                                "retention": "retained_demo_audit"})
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.proposal_reconcile", "status": "failed", "command_key": key,
                                          "error_type": type(error).__name__, "manual_cleanup_required": True})
        for identifier in proposals:
            try:
                value = await get("B.cleanup.proposal_read", "/api/v1/admin/ai/proposals/" + identifier)
                if value["status"] == "pending":
                    await resolve(value, "reject", "cleanup_" + identifier)
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.proposal", "status": "failed", "proposal_id": identifier,
                                          "error_type": type(error).__name__})
        if owner_id and (run_keys or case_keys):
            try:
                async with engine.connect() as connection:
                    for key, session_id in run_keys:
                        identifier = await connection.scalar(select(PlatformRun.id).where(
                            PlatformRun.owner_id == owner_id, PlatformRun.idempotency_key == key,
                            PlatformRun.session_id == session_id))
                        if identifier and identifier not in runs:
                            runs.append(identifier)
                    for key in case_keys:
                        receipt = await connection.scalar(select(CaseCommand.result_json).where(
                            CaseCommand.owner_id == owner_id, CaseCommand.idempotency_key == key))
                        if receipt and receipt["case_id"] not in cases:
                            cases.append(receipt["case_id"])
                check("B.cleanup.task_receipts", True)
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.task_receipts", "status": "failed",
                                          "error_type": type(error).__name__, "manual_cleanup_required": True})
        report["tracked_ids"] = {"sessions": sessions, "runs": runs, "cases": cases, "proposals": proposals}
        for run_id in runs:
            try:
                await request(admin, "B.cleanup.cancel", "POST", "/api/v1/runs/" + run_id + "/cancel")
                terminal = await wait(run_id)
                check("B.cleanup.run_terminal", terminal["status"] in {"completed", "failed", "cancelled", "interrupted"}, run_id=run_id)
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.run", "status": "failed", "run_id": run_id, "error_type": type(error).__name__})
        for identifier in cases:
            try:
                value = await get("B.cleanup.case_read", "/api/v1/service-cases/" + identifier)
                await request(admin, "B.cleanup.case_close", "POST", "/api/v1/service-cases/" + identifier + "/close",
                              json={"expected_case_version": value["version"], "reason": "user_ended", "idempotency_key": "accept_b_close_" + suffix})
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.case", "status": "failed", "case_id": identifier, "error_type": type(error).__name__})
        try:
            response = await demo.post("/api/v1/auth/logout")
            check("B.cleanup.logout", response.status_code == 200)
        except Exception as error:
            report["checks"].append({"id": "B.cleanup.logout", "status": "failed", "error_type": type(error).__name__})
        await demo.aclose()
        if account_id:
            try:
                await request(admin, "B.cleanup.disable", "PATCH", "/api/v1/admin/accounts/" + account_id, json={"active": False})
                async with engine.connect() as connection:
                    active = await connection.scalar(text("SELECT active FROM app_accounts WHERE id=:id"), {"id": account_id})
                account_mutation["active_after_cleanup"] = bool(active) if active is not None else None
                check("B.cleanup.inactive", active == 0)
            except Exception as error:
                report["checks"].append({"id": "B.cleanup.account", "status": "failed", "error_type": type(error).__name__})
        await engine.dispose()
    for module in report["module_results"]:
        applicable = [item for item in report["checks"] if item["id"].startswith(module + ".")]
        statuses = {item["status"] for item in applicable}
        report["module_results"][module] = "failed" if "failed" in statuses else "blocked" if "blocked" in statuses else "pending"
    statuses = {item["status"] for item in report["checks"]}
    report["status"] = "failed" if "failed" in statuses else "blocked" if "blocked" in statuses else "pending"
    return report
