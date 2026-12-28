from __future__ import annotations

import asyncio
import json
from pathlib import Path

from sqlalchemy import select, text

from zhanggui.api.app import create_app
from zhanggui.auth.models import AppAccount
from zhanggui.mcp_client.executor import ExternalMcpExecutor
from zhanggui.mcp_client.models import ExternalMcpServer
from zhanggui.mcp_client.policy import readonly_tool
from zhanggui.mcp_client.registry import tools_of


OUTPUT = Path("/tmp/firecrawl-acceptance.json")


def public_tool(tool: dict) -> dict:
    return {
        "name": tool.get("name"),
        "enabled": bool(tool.get("enabled")),
        "admin_readonly": bool(tool.get("admin_readonly")),
        "readonly": readonly_tool(tool, True),
    }


async def main() -> None:
    app = create_app()
    settings = app.state.settings
    report: dict = {
        "mcp_external_enabled": bool(settings.mcp_external_enabled),
        "kms_configured": bool(settings.mcp_external_kms_key),
        "firecrawl_env": bool(__import__("os").environ.get("FIRECRAWL_API_KEY")),
    }
    async with app.state.session_factory() as session:
        server = await session.scalar(select(ExternalMcpServer).where(ExternalMcpServer.slug == "firecrawl"))
        owner = await session.scalar(select(AppAccount.owner_id).where(AppAccount.username == "admin", AppAccount.active.is_(True)))
        if server is None:
            report["status"] = "missing_server"
            OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            print(json.dumps(report, ensure_ascii=False))
            return
        tools = tools_of(server)
        report["server"] = {
            "slug": server.slug,
            "endpoint": server.endpoint_url,
            "transport": server.transport,
            "auth_type": server.auth_type,
            "secret_configured": bool(server.encrypted_secret),
            "enabled": bool(server.enabled),
            "health_status": server.health_status,
            "tool_count": len(tools),
            "enabled_readonly": sum(1 for tool in tools if tool.get("enabled") and readonly_tool(tool, server.readonly_only)),
        }
        report["sample_tools"] = [public_tool(tool) for tool in tools[:8]]
        search = next((tool for tool in tools if tool.get("name") == "firecrawl_search"), None)
        report["search_schema"] = (search or {}).get("input_schema")
    executor = ExternalMcpExecutor(app.state.session_factory, settings)
    namespaced = "ext__firecrawl__firecrawl_credit_usage"
    try:
        result = await executor.call(
            owner=owner or "admin",
            namespaced_name=namespaced,
            arguments={"view": "current", "objective": "Confirm remaining public-source credits without exposing credentials"},
        )
        output = result.get("output") or {}
        preview = json.dumps(output, ensure_ascii=False)[:400]
        report["call"] = {
            "status": result.get("status"),
            "duration_ms": result.get("duration_ms"),
            "tool": namespaced,
            "output_preview": preview,
            "contains_authorization": "authorization" in preview.lower() or "bearer " in preview.lower(),
        }
    except Exception as error:
        report["call"] = {
            "status": "failed",
            "error": type(error).__name__,
            "code": getattr(error, "code", None),
            "message": str(error)[:180],
        }
    async with app.state.session_factory() as session:
        audit = (await session.execute(text(
            "select outcome, error_code, duration_ms, namespaced_tool from external_mcp_audit_logs "
            "where server_slug='firecrawl' order by created_at desc limit 3"
        ))).mappings().all()
        report["recent_audit"] = [dict(row) for row in audit]
    report["status"] = "passed" if report.get("call", {}).get("status") == "completed" else "partial"
    OUTPUT.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("status", "mcp_external_enabled", "server", "call", "recent_audit") if k in report}, ensure_ascii=False, default=str))


if __name__ == "__main__":
    asyncio.run(main())
