from pydantic import ValidationError
from sqlalchemy import exists, select, tuple_

from zhanggui.catalog.blocks import card_item, validate_block
from zhanggui.catalog.context import validate_snapshot
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.ingestion.models import KnowledgeDocument, KnowledgeRevision, KnowledgeSource


async def validate_result(session, snapshot: dict, result: dict, *, owner_id: str) -> None:
    await validate_snapshot(session, snapshot, owner_id=owner_id)
    if result.get("catalog_context") != snapshot["request"] or result.get("catalog_snapshot_fingerprint") != snapshot["fingerprint"]:
        raise PlatformError("CATALOG_RESULT_INVALID", "商品结果与提交时上下文不一致。", 500)
    items = {item["sku_id"]: item for item in snapshot["items"]}
    blocks = result.get("blocks")
    if not isinstance(blocks, list) or not blocks or len(blocks) > 100:
        raise PlatformError("CATALOG_RESULT_INVALID", "商品结果块缺失或超过上限。", 500)
    identifiers, actions, citations = set(), set(), set()
    try:
        for block in blocks:
            if not isinstance(block, dict) or not isinstance(block.get("id"), str) or block["id"] in identifiers:
                raise ValueError("Duplicate or missing block identity")
            identifiers.add(block["id"])
            kind = block.get("type")
            if kind in {"product_cards", "ui_action"}:
                facts = {key: value for key, value in block.items() if key not in {"id", "order", "deliveryVersion", "deliveryState"}}
                if kind == 'product_cards':
                    for item in facts['items']:
                        if 'categoryId' in item and item['categoryId'] != items[item['skuId']]['category_id']:
                            raise ValueError('Product category mismatch')
                    facts['items'] = [{key: value for key, value in item.items() if key not in {'coverUrl', 'coverStatus', 'categoryId'}} for item in facts['items']]
                checked = validate_block(facts)
                if kind == "product_cards":
                    if checked["items"] != [card_item(item) for item in snapshot["items"]]:
                        raise ValueError("Product facts differ from accepted snapshot")
                else:
                    if checked["contextId"] != snapshot["request"]["context_id"] or checked["contextVersion"] != snapshot["request"]["context_version"] or checked["actionId"] in actions:
                        raise ValueError("Action context mismatch")
                    actions.add(checked["actionId"])
                    action = checked["action"]
                    if action["kind"] == "apply_filters":
                        expected_filters = {key: snapshot["request"][key] for key in ("category_id", "q", "filters")}
                        expected_filters.update({"domain": snapshot["request"].get("domain"), "brand": snapshot["request"].get("brand"), "doc_status": snapshot["request"].get("doc_status", "all")})
                        if action["filters"] != expected_filters:
                            raise ValueError("Filters differ from accepted snapshot")
                    else:
                        sku_ids = action["skuIds"] if action["kind"] == "open_comparison" else [action["skuId"]]
                        if any(identifier not in items for identifier in sku_ids):
                            raise ValueError("Action object outside accepted snapshot")
                        if action["kind"] == "highlight_spec" and not any(spec["id"] == action["attributeId"] for spec in items[action["skuId"]]["specifications"]):
                            raise ValueError("Attribute outside product definition")
            elif kind == "citation":
                value = block["citation"]
                pair = (value["documentId"], value["revisionId"])
                target = (value['targetDocumentId'], value['targetRevisionId']) if value.get('relationType') else pair
                if not any(link["confirmed"] and (link["document_id"], link["revision_id"]) == target for item in items.values() for link in item["documents"]):
                    raise ValueError("Citation outside approved product documents")
                citations.add(pair)
            elif kind == 'figure_gallery':
                figures = block['figures']
                if not figures and block.get('status') == 'fallback':
                    continue
                if not 1 <= len(figures) <= 4 or any(not any(
                        citation.get('documentId') == figure['documentId'] and citation.get('revisionId') == figure['revisionId']
                        and (citation.get('pageStart') or 0) <= figure['page'] <= (citation.get('pageEnd') or 0)
                        for entry in blocks if entry.get('type') == 'citation' for citation in [entry['citation']]) for figure in figures):
                    raise ValueError('Figure outside cited pages')
            elif kind != "text" or not isinstance(block.get("text"), str):
                raise ValueError("Unexpected product result block")
    except (ValueError, TypeError, KeyError, ValidationError):
        raise PlatformError("CATALOG_RESULT_INVALID", "商品事实、引用或界面建议未通过快照复核。", 500) from None
    if citations:
        from zhanggui.knowledge.governance import validate_relations
        await validate_relations(session, [block['citation'] for block in blocks if block['type'] == 'citation'], lock=True, owner_id=owner_id)
        rows = (await session.execute(select(KnowledgeDocument.id, KnowledgeRevision.id).join(
            KnowledgeRevision, KnowledgeRevision.id == KnowledgeDocument.published_revision_id,
        ).where(tuple_(KnowledgeDocument.id, KnowledgeRevision.id).in_(sorted(citations)),
                KnowledgeRevision.document_id == KnowledgeDocument.id, KnowledgeRevision.status == "published",
                exists().where(KnowledgeSource.published_sha256 == KnowledgeDocument.id)).with_for_update())).all()
        if {tuple(row) for row in rows} != citations:
            raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "提交结果前资料发布状态已变化，回答未保存为成功。", 409)
