import re
import unicodedata
import uuid
from contextlib import AsyncExitStack
from zhanggui.knowledge.media_resolver import media_patch, MediaResolverService

from zhanggui.catalog.blocks import card_item, validate_block
from zhanggui.catalog.context import check_snapshot
from zhanggui.catalog.quality import readable_specification
from zhanggui.core.errors import PlatformError
from zhanggui.knowledge.capability import KnowledgeExecutor, to_blocks
from zhanggui.knowledge.scope import evidence_targets_in_scope
from zhanggui.knowledge.sufficiency import assess
from zhanggui.orchestration.delivery import publish_blocks, stable_blocks
from zhanggui.orchestration.harness import publish_progress
from zhanggui.service.routing import ensure_readonly_request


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
            if not spec['comparable'] or readable_specification(spec)['quality'] != 'known' or spec['value'] is None:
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


def manual_question_for_item(question, item, items):
    scoped = question
    for other in items:
        if other['sku_id'] == item['sku_id']:
            continue
        for value in (other['brand'], other['model_code']):
            if value:
                scoped = re.sub(re.escape(value), ' ', scoped, flags=re.IGNORECASE)
    scoped = re.sub(r"^.*?(?:再|然后|同时|并且)\s*(?:分别\s*)?(?:查|核对|查看).{0,24}?(?:手册|说明书|指南)", " ", scoped)
    scoped = re.sub(r"(?:分别依据各自手册回答|分别查(?:阅)?(?:两本|各自的)?(?:手册|说明书|指南)|各自的|各自|两本(?:手册|说明书)|目录规格)", " ", scoped)
    scoped = re.sub(r"[，,。；;？?！!和与及]+", " ", scoped)
    scoped = re.sub(r"\s+", " ", scoped).strip()
    return f"{item['brand']} {item['model_code']} 手册：{scoped or '用户询问的接口信息'}"


def product_manual_prompt(question, item):
    return (f"当前商品已由用户选定：{item['brand']} {item['model_code']}。"
            "仅核对该商品的适用资料；若证据只明确覆盖某个版本，按该版本条件表述，不推广到其他版本。"
            f"\n用户问题：{question}")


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
        await check_snapshot(self.sessions, snapshot, owner_id=context.owner_id)
        await publish_progress({"step_id": "catalog_snapshot", "step": "核对提交时的目录快照", "status": "success"})
        items, binding = snapshot["items"], snapshot["request"]
        try:
            ensure_readonly_request(payload["query"])
        except PlatformError as error:
            await publish_progress({"step_id": "catalog_safety", "step": "拒绝不安全目录请求", "status": "error"})
            blocks = stable_blocks("catalog-safety", [{
                "type": "text",
                "text": "当前目录咨询仅支持已绑定型号的只读资料核对，不执行设备操作、订单或退款，也不会忽略引用校验。请改为具体型号和资料问题。",
            }])
            return {
                "blocks": blocks,
                "catalog_context": binding,
                "catalog_snapshot_fingerprint": snapshot["fingerprint"],
                "answer_kind": "safety_reject",
                "safety": {"route": "safety.reject", "code": error.code},
            }
        blocks = []
        if items:
            cards = [card_item(item) for item in items]
            blocks.append(validate_block({"type": "product_cards", "schemaVersion": "catalog-blocks.v1", "items": cards,
                                          "fallbackText": "本次咨询使用的目录型号：" + "、".join(item["modelCode"] for item in cards)}))
        else:
            blocks.append({"type": "text", "text": "当前目录条件没有候选商品。请调整筛选后再咨询，不会使用其他型号代替。"})
        async def guard():
            await check_snapshot(self.sessions, snapshot, owner_id=context.owner_id)

        result_guard = guard
        assessments = {}

        def evaluate(item, question, selected, documents):
            specifications = mentioned_specifications(question, item["specifications"])
            decision = assess(question, selected, documents, model_code=item["model_code"], specifications=specifications)
            assessments[item["sku_id"]] = {**decision.summary(), "model_code": item["model_code"],
                "sources": [{"number": index, "document_id": chunk.document_id, "revision_id": chunk.revision_id,
                             "chunk_id": chunk.chunk_id, "page": chunk.page_start}
                            for index, chunk in enumerate(selected, 1)]}
            if decision.missing:
                blocks.append({"type": "text", "text": "暂无可核实数据：" + "、".join(decision.missing) + "。"})
            return decision
        blocks = stable_blocks("catalog-result", blocks)
        covers = None
        if items:
            card = blocks[0]
            loading = {**card, 'items': [{**value, 'categoryId': item['category_id'], 'coverStatus': 'loading'} for value, item in zip(card['items'], items)]}
            async def resolve():
                message = {'blocks': [loading]}
                await MediaResolverService(self.sessions, self.settings).rehydrate([message], context.owner_id)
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
            catalog = await self.knowledge.catalog(context.owner_id)
            linked = {(link["document_id"], link["revision_id"]) for link in item["documents"] if link["confirmed"]}
            documents = [document for document in catalog if (document["document_id"], document["revision_id"]) in linked and item["sku_id"] in document["sku_ids"].split(",")]
            selected = await self.knowledge.retrieve(payload["query"], revision_ids=[doc["revision_id"] for doc in documents],
                                                     model_code=item["model_code"], catalog=documents, owner_id=context.owner_id) if documents else []
            if selected and not evidence_targets_in_scope(selected, documents):
                raise PlatformError("KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH", "片段不属于当前型号适用资料。", 409)
            decision = evaluate(item, payload["query"], selected, documents)
            if decision.status in {"supported", "partially_supported"}:
                async def publication_guard():
                    await guard()
                    if not evidence_targets_in_scope(selected, await self.knowledge.catalog(context.owner_id)):
                        raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "手册版本已变化，请重新咨询。", 409)
                    if any(chunk.relation_type for chunk in selected):
                        await self.knowledge.check_relations(selected, context.owner_id)
                result_guard = publication_guard
                query = product_manual_prompt(payload["query"], item)
                query += "\n" + decision.guidance()
                if self.settings.knowledge_governance_read_enabled:
                    answer_blocks, fallback = await self.knowledge.answer_blocks(query, selected, context, guard=publication_guard, order=len(blocks), assessment=decision)
                else:
                    answer, fallback = await self.knowledge.answer_with_fallback(query, selected, guard=publication_guard, order=len(blocks), assessment=decision)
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
            wants_manuals = bool(re.search(r"手册|说明书|使用指南|接口|排查|怎么用|如何使用", payload["query"]))
            if len(items) > 1 and wants_manuals:
                answer_kinds = []
                scope_guards = []
                if binding["view"] == "comparison":
                    blocks.append({"type": "text", "text": comparison_answer(payload["query"], items)})
                blocks.append({"type": "text", "text": "以下分别核对每个型号的已确认适用资料；引用不会跨型号共用。"})
                available_catalog = await self.knowledge.catalog(context.owner_id)
                for item in items:
                    linked = {(link["document_id"], link["revision_id"]) for link in item["documents"] if link["confirmed"]}
                    documents = [document for document in available_catalog
                                 if (document["document_id"], document["revision_id"]) in linked and item["sku_id"] in document["sku_ids"].split(",")]
                    target_question = manual_question_for_item(payload["query"], item, items)
                    selected = await self.knowledge.retrieve(
                        target_question,
                        revision_ids=[doc["revision_id"] for doc in documents],
                        model_code=item["model_code"], catalog=documents, owner_id=context.owner_id,
                    ) if documents else []
                    if selected and not evidence_targets_in_scope(selected, documents):
                        raise PlatformError("KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH", "片段不属于当前型号适用资料。", 409)
                    blocks.append({"type": "text", "text": f"{item['brand']} {item['model_code']}："})
                    decision = evaluate(item, target_question, selected, documents)
                    if decision.status not in {"supported", "partially_supported"}:
                        blocks.append({"type": "text", "text": "未取得该型号已确认且当前发布的适用证据，未借用其他型号资料。"})
                        answer_kinds.append("no_evidence")
                        continue

                    async def item_guard(selected=selected, documents=documents):
                        await guard()
                        current_catalog = await self.knowledge.catalog(context.owner_id)
                        if not evidence_targets_in_scope(selected, current_catalog):
                            raise PlatformError("KNOWLEDGE_SCOPE_CHANGED", "型号资料版本或适用范围已变化，请重新咨询。", 409)
                        if any(chunk.relation_type for chunk in selected):
                            await self.knowledge.check_relations(selected, context.owner_id)

                    scope_guards.append(item_guard)

                    query = product_manual_prompt(target_question, item)
                    query += "\n" + decision.guidance()
                    if self.settings.knowledge_governance_read_enabled:
                        answer_blocks, fallback = await self.knowledge.answer_blocks(
                            query, selected, context, guard=item_guard, order=len(blocks), assessment=decision,
                        )
                    else:
                        answer, fallback = await self.knowledge.answer_with_fallback(
                            query, selected, guard=item_guard, order=len(blocks), assessment=decision,
                        )
                        answer_blocks = to_blocks(answer, selected)
                    await item_guard()
                    if answer_blocks and answer_blocks[0]["type"] == "text":
                        answer_blocks[0]["id"] = f"knowledge:{item['sku_id']}"
                    blocks.extend(answer_blocks)
                    answer_kinds.append("extractive_fallback" if fallback else "model")
                answer_kind = (answer_kinds[0] if answer_kinds and len(set(answer_kinds)) == 1
                               else "mixed" if answer_kinds and set(answer_kinds) <= {"model", "extractive_fallback"}
                               else "partial" if answer_kinds else "catalog_facts")
                if answer_kind == "no_evidence":
                    answer_kind = "catalog_facts"
                if scope_guards:
                    async def multi_scope_guard():
                        for scope_guard in scope_guards:
                            await scope_guard()
                    result_guard = multi_scope_guard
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
                                                  'manual_evidence_missing': decision.status in {"insufficient", "withheld"}}}
        return {"blocks": blocks, "catalog_context": binding, **governance,
                "evidence_assessments": assessments,
                "catalog_snapshot_fingerprint": snapshot["fingerprint"], "answer_kind": answer_kind}


class AutoExecutor:
    def __init__(self, catalog, legacy, router=None):
        self.catalog, self.legacy, self.router = catalog, legacy, router

    async def execute(self, payload, context):
        if "catalog_context" in payload:
            executor = self.catalog
        elif payload.get("case_id"):
            executor = self.legacy
        else:
            if self.router is None:
                raise PlatformError("CAPABILITY_UNAVAILABLE", "自动路由暂不可用，请选择明确的能力模式。", 503)
            return await self.router.execute(payload, context)
        if executor is None:
            raise PlatformError("CAPABILITY_UNAVAILABLE", "订单服务数据连接尚未配置，商品咨询不提供订单访问权限。", 503)
        return await executor.execute(payload, context)
