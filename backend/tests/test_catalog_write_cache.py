from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.api.routes import admin_proposals, catalog_management
from zhanggui.core.cache import CacheService


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["update_product", "review_specification", "review_document"])
async def test_catalog_write_reloads_warmed_detail(monkeypatch, operation):
    cache = CacheService()
    state = {"version": 1}
    await cache.get_or_set("catalog:sku:demo", 120, AsyncMock(return_value=dict(state)))

    async def mutate(*arguments):
        state["version"] = 2
        return {"catalog_version": 2}

    manager = SimpleNamespace(update=mutate, review_spec=mutate, review_document=mutate)
    monkeypatch.setattr(catalog_management, "manager", lambda *arguments: manager)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(cache=cache)))
    arguments = ["demo"] + (["attribute-or-link"] if operation != "update_product" else [])
    await getattr(catalog_management, operation)(*arguments, SimpleNamespace(), request, "owner")
    actual = await cache.get_or_set("catalog:sku:demo", 120, AsyncMock(return_value=dict(state)))
    assert actual["version"] == 2


@pytest.mark.asyncio
async def test_proposal_confirmation_reloads_warmed_catalog(monkeypatch):
    cache = CacheService()
    await cache.get_or_set("catalog:sku:demo", 120, AsyncMock(return_value={"variant_label": "before"}))
    service = SimpleNamespace(resolve=AsyncMock(return_value={"status": "confirmed", "command_type": "catalog.variant_label.set"}))
    monkeypatch.setattr(admin_proposals, "service", lambda *arguments: service)
    request = SimpleNamespace(app=SimpleNamespace(state=SimpleNamespace(cache=cache)))
    await admin_proposals.confirm("a" * 32, SimpleNamespace(), request, "owner")
    actual = await cache.get_or_set("catalog:sku:demo", 120, AsyncMock(return_value={"variant_label": "after"}))
    assert actual["variant_label"] == "after"
