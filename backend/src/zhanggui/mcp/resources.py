import json
from dataclasses import dataclass
from typing import Any

from zhanggui.catalog.application import read_catalog
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.repository import IngestionRepository
from zhanggui.mcp.authentication import authenticate
from zhanggui.mcp.policy import ensure_non_monetary_result


@dataclass(frozen=True, slots=True)
class ResourceDefinition:
    uri: str
    name: str
    description: str
    scope: str
    mime_type: str = "application/json"


RESOURCES = (
    ResourceDefinition(
        uri="zhanggui://catalog/categories",
        name="商品类目与属性定义",
        description="只读返回当前商品目录的类目与规格属性定义。",
        scope="catalog.read",
    ),
    ResourceDefinition(
        uri="zhanggui://knowledge/documents",
        name="已发布知识文档清单",
        description="只读返回当前已发布可用的归档知识文档元数据摘要。",
        scope="knowledge.original.read",
    ),
)


class ResourceService:
    def __init__(self, sessions, *, enabled: bool = False):
        self.sessions = sessions
        self.enabled = enabled

    async def list_resources(self, authorization: str | None) -> list[dict[str, Any]]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        return [
            {
                "uri": item.uri,
                "name": item.name,
                "description": item.description,
                "mimeType": item.mime_type,
            }
            for item in RESOURCES
            if item.scope in principal.scopes
        ]

    async def read_resource(self, authorization: str | None, uri: str) -> tuple[str, str]:
        principal = await authenticate(authorization, self.sessions, enabled=self.enabled)
        resource = next((item for item in RESOURCES if item.uri == str(uri)), None)
        if resource is None:
            raise PlatformError("MCP_RESOURCE_NOT_FOUND", "请求的 MCP 资源不存在。", 404)
        principal.require(resource.scope)
        if self.sessions is None:
            raise PlatformError("MCP_DEPENDENCY_UNAVAILABLE", "资源数据暂不可读取。", 503)
        if resource.uri == "zhanggui://catalog/categories":
            async with self.sessions() as session:
                payload = await read_catalog(session, "categories", None)
        elif resource.uri == "zhanggui://knowledge/documents":
            repo = IngestionRepository(self.sessions)
            listing = await repo.list_documents(limit=50, offset=0, status="published", reader=principal.owner_id)
            items = listing.get("items", []) if isinstance(listing, dict) else []
            payload = {
                "items": [
                    {
                        "document_id": item.get("id"),
                        "title": item.get("title") or item.get("name"),
                        "page_count": item.get("page_count"),
                        "published_revision_id": item.get("published_revision_id"),
                        "published_at": item.get("published_at"),
                    }
                    for item in items
                ],
                "total": listing.get("total", len(items)) if isinstance(listing, dict) else len(items),
            }
        else:
            raise PlatformError("MCP_RESOURCE_NOT_FOUND", "请求的 MCP 资源不存在。", 404)
        ensure_non_monetary_result(payload)
        text = json.dumps(payload, ensure_ascii=False)
        if len(text.encode()) > 262144:
            raise PlatformError("MCP_OUTPUT_LIMIT", "资源内容超过单次读取上限。", 422)
        return resource.mime_type, text
