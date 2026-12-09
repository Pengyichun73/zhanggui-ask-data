import re
import unicodedata
import uuid
from contextlib import AsyncExitStack
from zhanggui.knowledge.media_resolver import media_patch, MediaResolverService

from zhanggui.catalog.blocks import card_item, validate_block
from zhanggui.catalog.context import check_snapshot
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, to_blocks
from zhanggui.knowledge.scope import evidence_targets_in_scope
from zhanggui.orchestration.delivery import publish_blocks, stable_blocks
from zhanggui.orchestration.harness import publish_progress


def mentioned_specifications(question, specifications):
    def normalize(text):
        text = unicodedata.normalize('NFKC', text).casefold()
        return re.sub(r'[\s_‐‑‒–—−-]+', ' ', text).strip()

    query = normalize(question)
    matches = []
    for spec in specifications:
        aliases = {normalize(spec['label']), normalize(spec.get('key') or '')} - {''}
        for alias in aliases:
            left = r'(?<![a-z0-9])' if alias[0].isascii() and alias[0].isalnum() else ''
            right = r'(?![a-z0-9])' if alias[-1].isascii() and alias[-1].isalnum() else ''
            if re.search(left + re.escape(alias) + right, query):
                matches.append(spec)
                break
    return matches


def mentioned_specification(question, specifications):
    matches = mentioned_specifications(question, specifications)
    if len(matches) == 1 and matches[0]['quality'] == 'known':
        return matches[0]
    return None


def comparison_answer(question, items):
    if len({item['category_id'] for item in items}) != 1:
        return '请选择同类设备进行规格对比。'
    groups = []
    for item in items:
        lines = []
        for spec in mentioned_specifications(question, item['specifications']):
            if not spec['comparable'] or spec['quality'] != 'known' or not spec.get('source_title'):
                value = '不适用' if spec['quality'] == 'not_applicable' else '待核对'
            else:
                actual = spec['value']
                value = ('是' if actual else '否') if isinstance(actual, bool) else f"{actual}{spec['canonical_unit'] or ''}"
                source = spec['source_title']
                if spec.get('page_start'):
                    source += f"，PDF 第 {spec['page_start']} 页"
                value += f'（{source}）'
            lines.append(f"{spec['label']}：{value}")
        if lines:
            groups.append(item['model_code'] + '\n' + '\n'.join(lines))
    return '\n\n'.join(groups) or '已绑定所选型号。请指出想核对的规格，或在规格对比页查看已登记的差异和依据。'


class CatalogExecutor:
    def __init__(self, settings, sessions):
        self.settings, self.sessions = settings, sessions
        self.knowledge = KnowledgeExecutor(settings, sessions)

    async def execute(self, payload, context):
        async with AsyncExitStack() as stack:
            return await self._execute(payload, context, stack)

    async def _execute(self, payload, context, stack):
        snapshot = payload.get("catalog_snapshot")
        await publish_progress({"step_id": "catalog_snapshot", "step": "核对提交时的目录快照", "status": "running"})
        await check_snapshot(self.sessions, snapshot)
        await publish_progress({"step_id": "catalog_snapshot", "step": "核对提交时的目录快照", "status": "success"})
        items, binding = snapshot["items"], snapshot["request"]
        blocks = []
        if items:
            cards = [card_item(item) for item in items]
            blocks.append(validate_block({"type": "product_cards", "schemaVersion": "catalog-blocks.v1", "items": cards,
                                          "fallbackText": "本次咨询使用的目录型号：" + "、".join(item["modelCode"] for item in cards)}))
        else:
            blocks.append({"type": "text", "text": "当前目录条件没有候选商品。请调整筛选后再咨询，不会使用其他型号代替。"})
        async def guard():
            await check_snapshot(self.sessions, snapshot)

        result_guard = guard
        blocks = stable_blocks("catalog-result", blocks)
        covers = None
        if items:
            card = blocks[0]
            loading = {**card, 'items': [{**value, 'categoryId': item['category_id'], 'coverStatus': 'loading'} for value, item in zip(card['items'], items)]}
            async def resolve():
                message = {'blocks': [loading]}
                await MediaResolverService(self.sessions, self.settings).rehydrate([message])
                return message['blocks'][0]
            missing = {**loading, 'items': [{**item, 'coverStatus': 'fallback'} for item in loading['items']]}
            covers = await stack.enter_async_context(media_patch(loading, resolve, missing, guard,
                progressive=self.settings.knowledge_async_media_patch_enabled and self.settings.progressive_delivery_enabled))
            if not self.settings.knowledge_async_media_patch_enabled:
                blocks[0] = await covers
                await publish_blocks(blocks, guard)
        else:
            await publish_blocks(blocks, guard)
        if len(items) == 1:
            item = items[0]
            await publish_progress({"step_id": "catalog_manual", "step": "核对当前型号适用资料", "status": "running"})
            catalog = await self.knowledge.catalog()
            linked = {(link["document_id"], link["revision_id"]) for link in item["documents"] if link["confirmed"]}
            documents = [document for document in catalog if (document["document_id"], document["revision_id"]) in linked]
            selected = await self.knowledge.retrieve(payload["query"], revision_ids=[doc["revision_id"] for doc in documents],
                                                     model_code=item["model_code"], catalog=documents) if documents else []
            if selected and not evidence_targets_in_scope(selected, documents):
                raise PlatformError("KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH", "片段不属于当前型号适用资料。", 409)
            if selected:
                async def publication_guard():
                    await guard()
                    if not evidence_targets_in_scope(selected, await self.knowledge.catalog()):
                        raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "手册版本已变化，请重新咨询。", 409)
                    if any(chunk.relation_type for chunk in selected):
                        await self.knowledge.check_relations(selected)
                result_guard = publication_guard
                query = f'本次仅咨询目录型号 {item["brand"]} {item["model_code"]}。资料为适用范围依据，不证明未记载的功能或兼容性。\n用户问题：{payload["query"]}'
                if self.settings.knowledge_governance_read_enabled:
                    answer_blocks, fallback = await self.knowledge.answer_blocks(query, selected, context, guard=publication_guard, order=len(blocks))
                else:
                    answer, fallback = await self.knowledge.answer_with_fallback(query, selected, guard=publication_guard, order=len(blocks))
                    answer_blocks = to_blocks(answer, selected)
                await publication_guard()
                if answer_blocks and answer_blocks[0]["type"] == "text":
                    answer_blocks[0]["id"] = "knowledge:0"
                blocks.extend(answer_blocks)
                answer_kind = "extractive_fallback" if fallback else "model"
            else:
                blocks.append({"type": "text", "text": "未取得该型号已确认且当前发布的适用证据。以上仅为目录规格，不据此生成操作步骤或兼容性结论。"})
                answer_kind = "catalog_facts"
            await publish_progress({"step_id": "catalog_manual", "step": "核对当前型号适用资料", "status": "success"})
        else:
            text = (comparison_answer(payload['query'], items) if binding['view'] == 'comparison' and len(items) >= 2
                    else '请先确认要咨询的具体型号。以下商品由当前筛选条件确定，未进行优劣推荐，也未推断您的用途。')
            blocks.append({"type": "text", "text": text})
            answer_kind = "catalog_facts"
        for item in items[:4]:
            blocks.append(validate_block({"type": "ui_action", "schemaVersion": "storefront-actions.v1",
                "actionId": uuid.uuid4().hex, "contextId": binding["context_id"], "contextVersion": binding["context_version"],
                "action": {"kind": "open_product", "skuId": item["sku_id"]},
                "fallbackText": f'查看 {item["model_code"]} 商品详情（仅改变当前页面）'}))
        if len(items) == 1:
            known = mentioned_specification(payload['query'], items[0]['specifications'])
            if known:
                blocks.append(validate_block({"type": "ui_action", "schemaVersion": "storefront-actions.v1", "actionId": uuid.uuid4().hex,
                    "contextId": binding["context_id"], "contextVersion": binding["context_version"],
                    "action": {"kind": "highlight_spec", "skuId": items[0]["sku_id"], "attributeId": known["id"]},
                    "fallbackText": f'在详情页标出已登记规格「{known["label"]}」，并查看其资料依据'}))
        elif 2 <= len(items) <= 4:
            blocks.append(validate_block({"type": "ui_action", "schemaVersion": "storefront-actions.v1", "actionId": uuid.uuid4().hex,
                "contextId": binding["context_id"], "contextVersion": binding["context_version"],
                "action": {"kind": "open_comparison", "skuIds": [item["sku_id"] for item in items]},
                "fallbackText": "打开确定性规格对比；跨类或资料未齐时不生成优劣或兼容性结论"}))
        if binding["binding"] == "pinned" and (binding["category_id"] or binding["q"] or binding["filters"] or binding.get("domain") or binding.get("brand") or binding.get("doc_status", "all") != "all"):
            blocks.append(validate_block({"type": "ui_action", "schemaVersion": "storefront-actions.v1", "actionId": uuid.uuid4().hex,
                "contextId": binding["context_id"], "contextVersion": binding["context_version"],
                "action": {"kind": "apply_filters", "filters": {**{key: binding[key] for key in ("category_id", "q", "filters")},
                    "domain": binding.get("domain"), "brand": binding.get("brand"), "doc_status": binding.get("doc_status", "all")}},
                "fallbackText": "在货架重新应用本次咨询的目录筛选；保留当前固定绑定，不修改商品数据"}))
        await guard()
        if covers is not None:
            blocks[0] = await covers
        blocks = stable_blocks("catalog-result", blocks)
        await publish_blocks([block for block in blocks if block['type'] != 'product_cards'], result_guard)
        governance = {}
        if len(items) == 1:
            unknown = [spec['id'] for spec in mentioned_specifications(payload['query'], items[0]['specifications']) if spec['quality'] == 'unknown']
            governance = {'selection_observation': {'sku_id': items[0]['sku_id'], 'missing_attributes': unknown,
                                                  'manual_evidence_missing': not bool(selected)}}
        return {"blocks": blocks, "catalog_context": binding, **governance,
                "catalog_snapshot_fingerprint": snapshot["fingerprint"], "answer_kind": answer_kind}


class AutoExecutor:
    def __init__(self, catalog, legacy):
        self.catalog, self.legacy = catalog, legacy

    async def execute(self, payload, context):
        executor = self.catalog if "catalog_context" in payload else self.legacy
        if executor is None:
            raise PlatformError("CAPABILITY_UNAVAILABLE", "订单服务数据连接尚未配置，商品咨询不提供订单访问权限。", 503)
        return await executor.execute(payload, context)
