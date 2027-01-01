from typing import Any


GOALS = {
    'order': '订单查询', 'logistics': '物流查询', 'troubleshooting': '设备资料查证',
    'eligibility': '售后资格核对',
    'knowledge': '知识问答', 'analytics': '智能问数', 'service': '只读客服',
}
FALLBACK_REASONS = {
    'AI_TOKEN_LIMIT': '剩余 Token 预算不足，改用已授权资料摘录。',
    'AI_MODEL_CALL_LIMIT': '模型调用次数已达上限，改用已授权资料摘录。',
    'KNOWLEDGE_NLI_CONFLICT': '生成内容与资料存在冲突，已改用原文摘录。',
    'KNOWLEDGE_NLI_UNAVAILABLE': '未完成内容核对，已改用原文摘录。',
    'KNOWLEDGE_GENERATION_FAILED': '回答生成服务异常，改用已授权资料摘录。',
    'KNOWLEDGE_GENERATION_EMPTY': '模型未返回可用正文，改用已授权资料摘录。',
}
OUTCOME_STATUSES = {'succeeded', 'awaiting_input', 'not_found', 'insufficient_evidence', 'unavailable', 'failed'}
LIMITATIONS = {
    'RULE_INPUT_INCOMPLETE': '订单状态或签收时间无法确认，暂不能判断售后资格。',
    'ORDER_SCOPE_CHANGED': '订单状态或签收时间已变化，需要重新查询。',
    'KNOWLEDGE_EVIDENCE_CONFLICT': '适用资料之间存在冲突，未给出确定性结论。',
    'KNOWLEDGE_PARTIAL_SUPPORT': '适用资料只能支持部分内容，请核对未覆盖项。',
    'DEMO_MODEL_MAPPING': '订单与型号使用演示映射，尚无实物型号核验依据。',
    'PRODUCT_SCOPE_REQUIRED': '尚未确认商品型号或适用资料。',
    'KNOWLEDGE_NO_EVIDENCE': '适用资料中缺少足够依据。',
    'KNOWLEDGE_SCOPE_CONFLICT': '问题指定型号或版本与适用资料冲突。',
    'KNOWLEDGE_SCOPE_CHANGED': '资料关联或发布版本发生变化。',
    'KNOWLEDGE_EVIDENCE_SCOPE_MISMATCH': '检索证据与适用资料范围不一致。',
    'CATALOG_MANUAL_CONTEXT_REQUIRED': '设备资料需返回当前型号入口核对。',
    'CUSTOMER_SCOPE_REQUIRED': '当前身份缺少业务客户授权。',
    'ORDER_NOT_FOUND': '当前授权范围没有可读取的匹配订单。',
    'TECHNICAL_QUESTION_REQUIRED': '设备问题仍需补充说明。',
}


def _mapping(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _sequence(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def needs_review(result: dict[str, Any]) -> bool:
    """路由汇总和用户摘要对同一结果使用一致的核对条件。"""
    status = result.get('evidence_status') or _mapping(result.get('evidence_assessment')).get('status')
    nli = _mapping(result.get('nli_verification'))
    return (
        result.get('case_status') == 'needs_review'
        or result.get('answer_kind') in {'extractive_fallback', 'mixed', 'partial'}
        or _mapping(result.get('knowledge_scope')).get('status') in {'missing', 'ambiguous'}
        or status in {'withheld', 'ambiguous', 'insufficient', 'conflict', 'partially_supported', 'partial_with_gap'}
        or any(_mapping(item).get('status') != 'supported' for item in _mapping(result.get('evidence_assessments')).values())
        or any(_mapping(item).get('status') != 'succeeded' for item in _sequence(result.get('outcomes')))
        or any(_mapping(w).get('code') in {*LIMITATIONS, 'KNOWLEDGE_EXTRACTIVE_FALLBACK'}
               for w in _sequence(result.get('warnings')))
        or nli.get('status') == 'not_executed'
        or nli.get('binding_scope') == 'candidate_pool'
    )


def decision_summary(mode: str | None, result: dict[str, Any], *, metrics=None, fallback_codes=()) -> dict[str, Any]:
    route = 'catalog' if isinstance(result.get('catalog_context'), dict) else mode
    if route not in {'catalog', 'knowledge', 'analytics', 'service', 'auto'}:
        route = 'unknown'
    outcomes = _sequence(result.get('outcomes'))
    outcome_summary = [
        {'goal': GOALS[item['goal']], 'status': item['status'], 'evidence_count': len(_sequence(item.get('evidence_ids'))),
         **({'processing_path': item['processing_path']} if item.get('processing_path') in {'model', 'deterministic', 'extractive', 'mixed'} else {})}
        for item in outcomes if isinstance(item, dict) and item.get('goal') in GOALS
        and item.get('status') in OUTCOME_STATUSES
    ]
    plan = _mapping(result.get('_case_context'))
    goals = [item['goal'] for item in outcomes if isinstance(item, dict) and item.get('goal') in GOALS]
    if not goals:
        goals = [goal for goal in _sequence(plan.get('goals')) if isinstance(goal, str) and goal in GOALS]
    flow = _mapping(result.get('service')).get('flow_id')
    flow_goal = {'query_order_detail': 'order', 'query_shipping_order_logistics': 'logistics', 'check_postsale': 'eligibility'}.get(flow)
    if flow_goal and not goals:
        goals = [flow_goal]
    goals = list(dict.fromkeys(GOALS[goal] for goal in goals))
    if not goals:
        goals = {'catalog': ['目录型号咨询'], 'knowledge': ['知识资料问答'], 'analytics': ['经营问数']}.get(route, [])
    codes = {warning.get('code') for warning in _sequence(result.get('warnings'))
             if isinstance(warning, dict) and isinstance(warning.get('code'), str)}
    fallback = result.get('answer_kind') in {'extractive_fallback', 'mixed'} or 'KNOWLEDGE_EXTRACTIVE_FALLBACK' in codes
    answer_kind = result.get('answer_kind')
    if answer_kind not in {'model', 'extractive_fallback', 'mixed'}:
        answer_kind = 'unrecorded'
    processing_path = result.get('processing_path')
    if processing_path not in {'model', 'deterministic', 'extractive', 'mixed'}:
        paths = {item.get('processing_path') for item in outcome_summary if item.get('processing_path')}
        processing_path = next(iter(paths)) if len(paths) == 1 else 'mixed' if paths else 'unrecorded'
    reasons = [FALLBACK_REASONS[code] for code in dict.fromkeys(fallback_codes) if code in FALLBACK_REASONS] if fallback else []
    if fallback and not reasons:
        reasons = ['本次仅提供资料原文摘录；旧记录未保存具体生成异常原因。']
    sources, seen = [], set()
    for block in _sequence(result.get('blocks')):
        citation = block.get('citation') if isinstance(block, dict) and block.get('type') == 'citation' else None
        if not isinstance(citation, dict):
            continue
        key = (citation.get('documentId'), citation.get('revisionId'), citation.get('pageStart'), citation.get('pageEnd'))
        if key in seen:
            continue
        seen.add(key)
        title = citation.get('title')
        start, end = citation.get('pageStart'), citation.get('pageEnd')
        valid_pages = type(start) is int and type(end) is int and 0 < start <= end
        sources.append({'title': title[:512] if isinstance(title, str) else '已引用资料',
            'page_start': start if valid_pages else None, 'page_end': end if valid_pages else None})
    scope_status = _mapping(result.get('knowledge_scope')).get('status')
    scope = {
        'catalog': '本次绑定目录型号的快照和适用资料', 'knowledge': '本次实际引用的资料',
        'analytics': '本次问数返回的数据与口径', 'service': '本人已授权客户的只读业务流程',
        'auto': '本人已授权客户、所选订单商品与其适用资料', 'unknown': '旧记录未保存明确范围',
    }[route]
    if scope_status == 'specific':
        scope = '本次明确限定的已发布资料与实际引用'
    elif scope_status == 'ambiguous':
        scope = '资料范围存在歧义，等待用户选择后再生成答复'
    elif route == 'knowledge' or (route == 'auto' and '知识问答' in goals):
        scope = '本次已发布资料检索范围，未保存明确型号限定'
    if scope_status == 'missing':
        scope = '未找到问题指定型号的适用资料，未扩大检索范围'
    observation = _mapping(result.get('selection_observation'))
    limitations = [label for code, label in LIMITATIONS.items() if code in codes]
    nli = _mapping(result.get('nli_verification'))
    if nli.get('status') == 'not_executed':
        limitations.append('原文核对未执行，当前答复未标记为已核验。')
    elif nli.get('binding_scope') == 'candidate_pool':
        limitations.append('部分正文未绑定到具体引用，当前答复需人工核对。')
    routing = _mapping(result.get('routing'))
    if route == 'auto' and routing.get('status') == 'partial':
        limitations.append('本次只有部分目标完成，未完成目标需要单独核对。')
    if isinstance(observation, dict) and observation.get('missing_attributes'):
        limitations.append('本次提及的部分规格仍为未知，不能据此判定不支持。')
    if isinstance(observation, dict) and observation.get('manual_evidence_missing'):
        limitations.append('本次目录回答没有对应手册片段，目录事实不等同手册结论。')
    rules = {
        'catalog': ['沿用本次绑定的目录快照，不将未知规格补成已知。', '界面建议不执行商品或订单数据变更。'],
        'knowledge': (['本次资料范围已按明确型号或版本限定。'] if scope_status == 'specific' else
                      ['本次未完成明确型号或版本限定，不把检索命中当作适用性证明。'])
                     + ['原文摘录与模型答复分别标识。'],
        'analytics': ['只读 SQL 校验与数据口径保留，不能由执行成功推定答案正确。'],
        'service': ['按显式只读流程执行，订单与售后写操作不在本次能力范围。'],
        'auto': ['分别处理已识别目标，订单事实与手册证据分别取用。', '授权、型号或资料不明确时不猜测业务结果。'],
    }.get(route, [])
    waiting = result.get('status') == 'awaiting_input' or bool(result.get('interaction'))
    review = needs_review(result) or bool(limitations)
    return {'schema_version': 'decision-summary.v1', 'route': route, 'goals': goals, 'rules': rules,
        'outcomes': outcome_summary,
        'answer_kind': answer_kind,
        'processing_path': processing_path,
        'state': 'needs_input' if waiting else 'needs_review' if review else 'returned',
        'evidence_scope': scope, 'evidence_count': len(sources), 'sources': sources[:8],
        'fallback': {'used': fallback, 'reasons': reasons[:3]}, 'limitations': limitations[:16],
        'metrics': metrics}
