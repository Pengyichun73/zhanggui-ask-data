import asyncio
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from sqlalchemy import select, update

from zhanggui.admin.models import AdminRoleBinding
from zhanggui.auth.models import AppAccount
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.mcp.authentication import READ_SCOPES
from zhanggui.mcp.credentials import CredentialService
from zhanggui.mcp.models import McpApiKey, McpAuditLog
from zhanggui.mcp.prompts import PROMPTS
from zhanggui.mcp.resources import RESOURCES
from zhanggui.mcp.tools import TOOLS
from zhanggui.storage.models import utc_now_naive


async def main():
    settings = load_settings()
    engine = create_database_engine(settings)
    sessions = create_session_factory(engine)
    service = CredentialService(sessions)
    issued = []
    report = {"schema_version": "mcp-surface-acceptance.v1", "checks": [], "temporary_credentials": [],
              "scope": "官方协议发现、资源、提示词、权限与临时 Key 生命周期；不替代真实应用登录。",
              "model_calls": 0, "business_mutations": [], "status": "running"}
    digest = hashlib.sha256()
    root = Path("/app/backend/src")
    for source in sorted(root.rglob("*.py")):
        digest.update(source.relative_to(root).as_posix().encode())
        digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    report["source_sha256"] = digest.hexdigest()
    endpoint = os.environ.get("MCP_ENDPOINT", "http://127.0.0.1:8011/mcp")

    def record(identifier, condition, **details):
        report["checks"].append({"id": identifier, "status": "passed" if condition else "failed", **details})

    async def issue(owner, scopes):
        credential = await service.issue(owner, "后端模块验收 MCP 协议临时凭据", scopes, valid_days=1)
        issued.append((owner, credential.id))
        report["temporary_credentials"].append({"id": credential.id, "revoked": False})
        return credential

    async def revoke(owner, credential):
        await service.revoke(owner, credential.id)
        next(item for item in report["temporary_credentials"] if item["id"] == credential.id)["revoked"] = True

    async def connect(credential, action):
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + credential.key}, trust_env=False, timeout=25) as http:
            async with streamable_http_client(endpoint, http_client=http) as streams:
                async with ClientSession(streams[0], streams[1]) as client:
                    await client.initialize()
                    return await action(client)

    try:
        async with sessions() as session:
            account = await session.scalar(select(AppAccount).join(AdminRoleBinding, AdminRoleBinding.owner_id == AppAccount.owner_id).where(
                AppAccount.active.is_(True), AppAccount.must_change_password.is_(False),
                AdminRoleBinding.role == "super_admin", AdminRoleBinding.active.is_(True)).order_by(AppAccount.id).limit(1))
        if account is None:
            raise RuntimeError("eligible_super_admin_owner_unavailable")
        credential = await issue(account.owner_id, sorted(READ_SCOPES))

        async def full_surface(client):
            tools = await client.list_tools()
            record("tools.discovery", {tool.name for tool in tools.tools} == {tool.name for tool in TOOLS}, count=len(tools.tools))
            resources = await client.list_resources()
            record("resources.discovery", {str(item.uri) for item in resources.resources} == {item.uri for item in RESOURCES}, count=len(resources.resources))
            for definition in RESOURCES:
                result = await client.read_resource(definition.uri)
                content = "".join(getattr(item, "text", "") for item in result.contents)
                payload = json.loads(content)
                record("resource.read." + definition.uri, isinstance(payload, dict), sha256=hashlib.sha256(content.encode()).hexdigest())
            prompts = await client.list_prompts()
            record("prompts.discovery", {item.name for item in prompts.prompts} == {item.name for item in PROMPTS}, count=len(prompts.prompts))
            for definition in PROMPTS:
                arguments = {item.name: "基于现有资料进行只读查询" for item in definition.arguments if item.required}
                result = await client.get_prompt(definition.name, arguments)
                record("prompt.get." + definition.name, bool(result.messages))
            result = await client.call_tool("catalog_list_categories", {})
            record("tool.catalog_categories", not result.is_error)
            result = await client.call_tool("knowledge_list_documents", {"limit": 2, "offset": 0})
            record("tool.knowledge_documents", not result.is_error)
            await revoke(account.owner_id, credential)
            try:
                await client.list_tools()
            except Exception:
                async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + credential.key}, trust_env=False, timeout=10) as http:
                    response = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
                    record("credential.revoked", response.status_code == 401, http_status=response.status_code)
            else:
                record("credential.revoked", False)

        await connect(credential, full_surface)
        limited = await issue(account.owner_id, ["catalog.read"])

        async def limited_surface(client):
            tools = await client.list_tools()
            record("tools.scope_filter", {tool.name for tool in tools.tools} == {tool.name for tool in TOOLS if tool.scope == "catalog.read"})
            resources = await client.list_resources()
            record("resources.scope_filter", {str(item.uri) for item in resources.resources} == {item.uri for item in RESOURCES if item.scope == "catalog.read"})
            prompts = await client.list_prompts()
            record("prompts.scope_filter", {item.name for item in prompts.prompts} == {item.name for item in PROMPTS if item.scope == "catalog.read"})
            for definition in TOOLS:
                if definition.scope == "catalog.read":
                    continue
                result = await client.call_tool(definition.name, {})
                content = "".join(getattr(item, "text", "") for item in result.content or [])
                record("tool.scope_denied." + definition.name, result.is_error and "MCP_SCOPE_REQUIRED" in content)

        await connect(limited, limited_surface)
        await revoke(account.owner_id, limited)
        expired = await issue(account.owner_id, ["catalog.read"])
        async with sessions() as session, session.begin():
            await session.execute(update(McpApiKey).where(McpApiKey.id == expired.id).values(expires_at=utc_now_naive() - timedelta(seconds=1)))
        async with httpx2.AsyncClient(headers={"Authorization": "Bearer " + expired.key}, trust_env=False, timeout=10) as http:
            response = await http.post(endpoint, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
            record("credential.expired", response.status_code == 401, http_status=response.status_code)
        await revoke(account.owner_id, expired)
        async with sessions() as session:
            audit = list((await session.scalars(select(McpAuditLog).where(McpAuditLog.credential_id.in_([identifier for owner, identifier in issued])))).all())
        report["audit_count"] = len(audit)
        record("audit.actual_invocations", bool(audit) and all(item.owner_id == account.owner_id for item in audit)
               and any(item.tool_name == "catalog_list_categories" and item.outcome == "completed" for item in audit)
               and any(item.error_code == "MCP_SCOPE_REQUIRED" for item in audit))
    except Exception as error:
        report["checks"].append({"id": "protocol.execution", "status": "blocked", "error_type": type(error).__name__})
    finally:
        for owner, identifier in issued:
            try:
                await service.revoke(owner, identifier)
                next(item for item in report["temporary_credentials"] if item["id"] == identifier)["revoked"] = True
            except Exception as error:
                report["checks"].append({"id": "cleanup." + identifier, "status": "failed", "error_type": type(error).__name__})
        record("cleanup.temporary_credentials", all(item["revoked"] for item in report["temporary_credentials"]))
        report["status"] = "failed" if any(item["status"] == "failed" for item in report["checks"]) else "blocked" if any(item["status"] == "blocked" for item in report["checks"]) else "passed"
        if engine is not None:
            await engine.dispose()
        print("MCP_SURFACE_RESULT=" + json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
