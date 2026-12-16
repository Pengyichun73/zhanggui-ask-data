import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from zhanggui.catalog.capability import CatalogExecutor
from zhanggui.knowledge.repository import KnowledgeChunk


def item(sku_id, category_id, brand, model_code, document_id, revision_id):
    return {
        "sku_id": sku_id, "category_id": category_id, "name": model_code, "brand": brand,
        "model_code": model_code, "catalog_version": 1, "specifications": [],
        "documents": [{"document_id": document_id, "revision_id": revision_id, "confirmed": True}],
    }


@pytest.mark.asyncio
async def test_multi_category_catalog_query_answers_each_manual_in_its_own_scope(monkeypatch):
    from zhanggui.catalog import capability as module

    items = [
        item("router-sku", "router", "Tenda", "AC10 V4.0", "router-doc", "router-rev"),
        item("monitor-sku", "display", "Lenovo", "ThinkVision T27i-30", "monitor-doc", "monitor-rev"),
    ]
    binding = {"context_id": "catalog-context-id-1234", "context_version": 1, "binding": "pinned",
               "view": "comparison", "category_id": None, "q": "", "filters": [], "sku_ids": [item["sku_id"] for item in items]}
    snapshot = {"items": items, "request": binding, "fingerprint": "snapshot-fingerprint"}
    catalog = [
        {"document_id": "router-doc", "revision_id": "router-rev", "title": "Tenda AC10 V4.0 用户手册"},
        {"document_id": "monitor-doc", "revision_id": "monitor-rev", "title": "Lenovo ThinkVision T27i-30 用户手册"},
    ]
    monkeypatch.setattr(module, "check_snapshot", AsyncMock())
    monkeypatch.setattr(module, "publish_progress", AsyncMock())
    monkeypatch.setattr(module, "publish_blocks", AsyncMock())

    @asynccontextmanager
    async def immediate_media(loading, resolve, fallback, guard, *, progressive):
        async def result():
            return {**loading, "items": [{**value, "coverStatus": "fallback"} for value in loading["items"]]}
        yield asyncio.create_task(result())

    monkeypatch.setattr(module, "media_patch", immediate_media)
    settings = SimpleNamespace(knowledge_async_media_patch_enabled=False, progressive_delivery_enabled=False,
                               knowledge_governance_read_enabled=False)
    executor = CatalogExecutor(settings, None)
    executor.knowledge.catalog = AsyncMock(return_value=catalog)
    chunks = {
        "AC10 V4.0": KnowledgeChunk("router-chunk", "Router manual evidence " * 8, catalog[0]["title"],
            "Interface", "Network", .9, document_id="router-doc", revision_id="router-rev", page_start=4),
        "ThinkVision T27i-30": KnowledgeChunk("monitor-chunk", "Monitor manual evidence " * 8, catalog[1]["title"],
            "Input source", "Display", .9, document_id="monitor-doc", revision_id="monitor-rev", page_start=7),
    }
    executor.knowledge.retrieve = AsyncMock(side_effect=lambda query, **kwargs: [chunks[kwargs["model_code"]]])
    executor.knowledge.answer_with_fallback = AsyncMock(side_effect=lambda query, selected, **kwargs: (f"Answer for {selected[0].document_id}", False))

    result = await executor.execute({"catalog_snapshot": snapshot,
        "query": "先比较 Tenda AC10 V4.0 和 ThinkVision T27i-30 的目录规格，再分别查两本手册是否说明各自的接口。"},
        SimpleNamespace())

    assert [call.kwargs["model_code"] for call in executor.knowledge.retrieve.await_args_list] == ["AC10 V4.0", "ThinkVision T27i-30"]
    assert all("ThinkVision T27i-30" not in call.args[0] for call in executor.knowledge.retrieve.await_args_list[:1])
    assert all("AC10 V4.0" not in call.args[0] for call in executor.knowledge.retrieve.await_args_list[1:])
    citations = [block["citation"]["documentId"] for block in result["blocks"] if block["type"] == "citation"]
    assert citations == ["router-doc", "monitor-doc"]
    assert result["answer_kind"] == "model"
    assert any("请选择同类设备进行规格对比" in block.get("text", "") for block in result["blocks"])
    assert any(block.get("text", "").startswith("以下分别核对") for block in result["blocks"])
