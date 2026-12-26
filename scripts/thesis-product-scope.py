import asyncio
import hashlib
import json
import sys
import time

from sqlalchemy import select

from zhanggui.catalog.models import DocumentLink, Sku
from zhanggui.core.config import load_settings
from zhanggui.core.database import create_database_engine, create_session_factory
from zhanggui.knowledge.capability import KnowledgeExecutor
from zhanggui.knowledge.scope import requires_item_scope_clarification, resolve_scope


PRODUCTS = ('tenda-ac8-v5', 'tenda-ac10-v4', 'h3c-er2100', 'h3c-ner214w')
CASES = [
    ('supported', PRODUCTS[:1], 'WAN 和 LAN 接口各有几个，速率是多少？'),
    ('similar', PRODUCTS[1:2], '如何设置无线网络名称？'),
    ('ambiguous', (), '路由器如何恢复出厂设置？'),
    ('withheld', PRODUCTS[2:3], '如何登录管理页面？'),
    ('insufficient', PRODUCTS[3:], '出厂时每台设备的实测待机功耗是多少？'),
    ('compare', PRODUCTS[:2], '两款设备的有线网口配置有哪些差异？'),
]


FORMAL = [
    ('supported', PRODUCTS[:1], 'WAN 口标称速率是多少？'),
    ('supported', PRODUCTS[:1], 'LAN 口标称速率是多少？'),
    ('supported', PRODUCTS[:1], '共有多少个 LAN 接口？'),
    ('supported', PRODUCTS[:1], '共有多少个 WAN 接口？'),
    ('supported', PRODUCTS[:1], '无线频段有哪些？'),
    ('supported', PRODUCTS[:1], '2.4GHz 标称无线速率是多少？'),
    ('supported', PRODUCTS[:1], '5GHz 标称无线速率是多少？'),
    ('supported', PRODUCTS[:1], '外置天线数量是多少？'),
    ('supported', PRODUCTS[:1], '设备外形尺寸是多少？'),
    ('supported', PRODUCTS[:1], '电源适配器输出规格是什么？'),
    ('similar', PRODUCTS[1:2], '如何修改无线密码？'),
    ('similar', PRODUCTS[1:2], '怎样更改管理密码？'),
    ('similar', PRODUCTS[1:2], '如何开启访客网络？'),
    ('similar', PRODUCTS[1:2], '如何调整无线信道？'),
    ('similar', PRODUCTS[1:2], '怎样配置动态 IP 上网？'),
    ('similar', PRODUCTS[1:2], '如何设置静态 IP？'),
    ('similar', PRODUCTS[1:2], '如何设置定时重启？'),
    ('similar', PRODUCTS[1:2], '如何备份配置？'),
    ('similar', PRODUCTS[1:2], '怎样恢复配置文件？'),
    ('similar', PRODUCTS[1:2], '如何升级固件？'),
    ('ambiguous', (), '路由器如何修改登录密码？'),
    ('ambiguous', (), '路由器怎么配置拨号上网？'),
    ('ambiguous', (), '路由器怎样开启无线网络？'),
    ('ambiguous', (), '如何重启路由器？'),
    ('ambiguous', (), '路由器怎么连接宽带？'),
    ('ambiguous', (), '如何设置路由器访客网络？'),
    ('ambiguous', (), '怎样修改路由器的 LAN 地址？'),
    ('ambiguous', (), '如何升级路由器固件？'),
    ('ambiguous', (), '路由器怎么配置端口转发？'),
    ('ambiguous', (), '如何设置路由器的无线密码？'),
    ('withheld', PRODUCTS[2:3], '管理地址是什么？'),
    ('withheld', PRODUCTS[2:3], '出厂默认用户名是什么？'),
    ('withheld', PRODUCTS[2:3], '初次登录要输入什么密码？'),
    ('withheld', PRODUCTS[2:3], '如何修改管理端口？'),
    ('withheld', PRODUCTS[2:3], '怎样配置 WAN 地址？'),
    ('withheld', PRODUCTS[2:3], '怎样设置 DHCP 服务？'),
    ('withheld', PRODUCTS[2:3], '如何恢复出厂配置？'),
    ('withheld', PRODUCTS[2:3], '如何连接管理终端？'),
    ('withheld', PRODUCTS[2:3], '如何配置访问控制？'),
    ('withheld', PRODUCTS[2:3], '如何查看系统日志？'),
    ('insufficient', PRODUCTS[3:], '这台设备昨天的实际耗电量是多少？'),
    ('insufficient', PRODUCTS[3:], '这台设备的出厂序列号是多少？'),
    ('insufficient', PRODUCTS[3:], '本机上周的实际故障次数是多少？'),
    ('insufficient', PRODUCTS[3:], '本机当前 CPU 温度是多少？'),
    ('insufficient', PRODUCTS[3:], '本机昨天的峰值流量是多少？'),
    ('insufficient', PRODUCTS[3:], '本机最近一次重启时间是什么？'),
    ('insufficient', PRODUCTS[3:], '本机现在的运行时长是多少？'),
    ('insufficient', PRODUCTS[3:], '这台设备当前连接了多少用户？'),
    ('insufficient', PRODUCTS[3:], '这台设备的实际采购日期是哪天？'),
    ('insufficient', PRODUCTS[3:], '这台设备最近一次维修时间是哪天？'),
    ('compare', PRODUCTS[:2], '两款设备的无线频段有何不同？'),
    ('compare', PRODUCTS[:2], '比较两款设备的天线数量。'),
    ('compare', PRODUCTS[:2], '两款设备的 5GHz 标称速率有何差异？'),
    ('compare', PRODUCTS[:2], '比较两款设备的供电规格。'),
    ('compare', PRODUCTS[:2], '两款设备外形尺寸有何不同？'),
    ('compare', PRODUCTS[:2], '比较两款设备的 WAN 口数量。'),
    ('compare', PRODUCTS[:2], '两款设备的 LAN 口速率是否一致？'),
    ('compare', PRODUCTS[:2], '比较两款设备昨天的实际流量。'),
    ('compare', PRODUCTS[:2], '两款设备当前温度差多少？'),
    ('compare', PRODUCTS[:2], '比较两台设备上周实际故障次数。'),
]


async def experiment(engine, settings):
    executor = KnowledgeExecutor(settings, create_session_factory(engine))

    async def snapshot():
        catalog = await executor.catalog()
        published = {(item['document_id'], item['revision_id']): item for item in catalog}
        async with engine.connect() as connection:
            links = await connection.execute(select(Sku.id, Sku.model_code, DocumentLink.document_id,
                DocumentLink.revision_id).join(DocumentLink).where(Sku.id.in_(PRODUCTS), DocumentLink.confirmed.is_(True))
                .order_by(Sku.id, DocumentLink.id))
        return [(sku, model, published[doc, rev]) for sku, model, doc, rev in links if (doc, rev) in published]

    frozen = await snapshot()
    models = {sku: model for sku, model, doc in frozen}
    if set(models) != set(PRODUCTS):
        raise RuntimeError('frozen product binding missing')
    corpus = [doc for sku, model, doc in frozen]
    cases = FORMAL if '--formal' in sys.argv else CASES
    manifest = dict(products=frozen, cases=cases, model=settings.knowledge_llm_model or settings.llm_model)
    batch = hashlib.sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    print(json.dumps(dict(batch=batch, manifest=manifest)), flush=True)
    for index, (case, targets, query) in enumerate(cases):
        question = ' '.join([*(models[sku] for sku in targets), query])
        allowed = [doc for sku, model, doc in frozen if sku in targets and case != 'withheld']
        for scoped in ((False, True) if index % 2 == 0 else (True, False)):
            if await snapshot() != frozen:
                raise RuntimeError('publication changed')
            row = dict(batch=batch, case=case, pair=index + 1, scoped=scoped, question=question, evidence=[], status='failed')
            started = time.monotonic()
            try:
                async with asyncio.timeout(100):
                    documents = allowed if scoped else corpus
                    if not documents and scoped and targets:
                        row['status'] = 'no_evidence'
                    elif scoped and not targets and requires_item_scope_clarification(query, resolve_scope(query, corpus), corpus):
                        row['status'] = 'clarify'
                    else:
                        chunks = await executor.retrieve(query, catalog=documents,
                            revision_ids=[doc['revision_id'] for doc in documents])
                        for chunk in chunks:
                            row['evidence'].append(dict(chunk=chunk.chunk_id, revision=chunk.revision_id,
                                document=chunk.document_id, text=chunk.content, in_scope=any(
                                    (chunk.document_id, chunk.revision_id) == (doc['document_id'], doc['revision_id']) for doc in allowed)))
                        if chunks:
                            answer = await executor.answer(question, chunks, allow_token_delivery=False,
                                first_text_timeout=settings.knowledge_first_text_timeout_seconds)
                            row.update(status='model', answer=answer, review=None)
                        else:
                            row['status'] = 'no_evidence'
            except Exception as failure:
                row['error'] = getattr(failure, 'code', type(failure).__name__)
            if await snapshot() != frozen:
                raise RuntimeError('publication changed')
            row['seconds'] = round(time.monotonic() - started, 3)
            print(json.dumps(row), flush=True)


async def main():
    settings = load_settings()
    engine = create_database_engine(settings)
    try:
        await experiment(engine, settings)
    finally:
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
