from datetime import datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from zhanggui.core.errors import PlatformError
from zhanggui.mcp.authentication import Principal
from zhanggui.mcp.prompts import PROMPTS, PromptService
from zhanggui.mcp.resources import RESOURCES, ResourceService


def principal(*scopes):
    return Principal(owner_id="test-owner", credential_id="test-credential", scopes=frozenset(scopes),
                     expires_at=datetime.now() + timedelta(hours=1))


@pytest.mark.asyncio
async def test_discovery_filters_resources_and_prompts_by_scope(monkeypatch):
    identity = principal("catalog.read")
    monkeypatch.setattr("zhanggui.mcp.resources.authenticate", AsyncMock(return_value=identity))
    monkeypatch.setattr("zhanggui.mcp.prompts.authenticate", AsyncMock(return_value=identity))
    resources = await ResourceService(None, enabled=True).list_resources("test")
    prompts = await PromptService(None, enabled=True).list_prompts("test")
    assert [resource["uri"] for resource in resources] == ["zhanggui://catalog/categories"]
    assert [prompt["name"] for prompt in prompts] == ["product_selection_assist"]


@pytest.mark.asyncio
@pytest.mark.parametrize("definition", RESOURCES)
async def test_resource_read_checks_scope_before_data_access(monkeypatch, definition):
    monkeypatch.setattr("zhanggui.mcp.resources.authenticate", AsyncMock(return_value=principal()))
    with pytest.raises(PlatformError) as caught:
        await ResourceService(None, enabled=True).read_resource("test", definition.uri)
    assert caught.value.status_code == 403


@pytest.mark.asyncio
@pytest.mark.parametrize("definition", PROMPTS)
async def test_prompt_requires_scope_and_required_arguments(monkeypatch, definition):
    authentication = AsyncMock(return_value=principal())
    monkeypatch.setattr("zhanggui.mcp.prompts.authenticate", authentication)
    service = PromptService(None, enabled=True)
    with pytest.raises(PlatformError) as caught:
        await service.get_prompt("test", definition.name, {})
    assert caught.value.status_code == 403
    authentication.return_value = principal(definition.scope)
    with pytest.raises(PlatformError) as caught:
        await service.get_prompt("test", definition.name, {})
    assert caught.value.code == "MCP_ARGUMENTS_INVALID"
    arguments = {argument.name: "真实样例" for argument in definition.arguments if argument.required}
    result = await service.get_prompt("test", definition.name, arguments)
    assert result["messages"][0]["role"] == "user"
    assert "真实样例" in result["messages"][0]["content"]["text"]


@pytest.mark.asyncio
async def test_catalog_resource_uses_existing_catalog_application(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.resources.authenticate", AsyncMock(return_value=principal("catalog.read")))
    read = AsyncMock(return_value={"items": [{"id": "real-category"}]})
    monkeypatch.setattr("zhanggui.mcp.resources.read_catalog", read)

    class Session:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *arguments):
            return False

    mime, content = await ResourceService(Session, enabled=True).read_resource("test", "zhanggui://catalog/categories")
    assert mime == "application/json"
    assert "real-category" in content
    read.assert_awaited_once()


@pytest.mark.asyncio
async def test_unknown_resource_and_prompt_do_not_fall_back(monkeypatch):
    monkeypatch.setattr("zhanggui.mcp.resources.authenticate", AsyncMock(return_value=principal("catalog.read")))
    monkeypatch.setattr("zhanggui.mcp.prompts.authenticate", AsyncMock(return_value=principal("catalog.read")))
    for operation in [ResourceService(None).read_resource("test", "zhanggui://unknown"),
                      PromptService(None).get_prompt("test", "unknown", {})]:
        with pytest.raises(PlatformError) as caught:
            await operation
        assert caught.value.status_code == 404
