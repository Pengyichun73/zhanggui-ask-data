import hashlib
import json
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / '.deploy/p11-formal-model'
QUERY = '''
import asyncio, json, sys
from sqlalchemy import select
from zhanggui.api.app import create_app
from zhanggui.catalog.models import Product, Sku
from zhanggui.knowledge.ingestion.models import KnowledgeRevision
from zhanggui.knowledge.repository import KnowledgeVectorStore
from zhanggui.unified.repository import ScopeRepository

async def collect(request):
    app = create_app()
    settings = app.state.settings
    scopes = ScopeRepository(app.state.session_factory)
    async with app.state.session_factory() as session:
        revisions = dict((await session.execute(select(KnowledgeRevision.id, KnowledgeRevision.document_id)
            .where(KnowledgeRevision.id.in_(request['revisions'])))).all())
        rows = await session.execute(select(Sku.id, Product.brand, Sku.model_code).join(Product, Sku.product_id == Product.id)
            .where(Sku.id.in_(request['selectors'])))
        products = {sku: dict(product_id=sku, brand=brand, full_model=model) for sku, brand, model in rows}
    for sku, product in products.items():
        scope = await scopes.catalog_knowledge_scope(sku, settings.knowledge_ingest_collection, settings.knowledge_embedding_model)
        product['current_revisions'] = [doc['revision_id'] for doc in scope['documents']]
    store = KnowledgeVectorStore(settings, ingestion=True)
    chunks = []
    try:
        for start in range(0, len(request['chunks']), 50):
            chunks.extend(store.client.query(collection_name=settings.knowledge_ingest_collection,
                filter='chunk_id in ' + json.dumps(request['chunks'][start:start+50]),
                output_fields=['chunk_id','document_id','revision_id','title','item_name','page_start','page_end','content'],
                consistency_level='Strong', timeout=30))
    finally:
        store.close()
    print('RESULT=' + json.dumps(dict(chunks=chunks, products=products, revisions=revisions)))

asyncio.run(collect(json.load(sys.stdin)))
'''


def read(name):
    return json.loads((BASE / name).read_bytes())


def identity(item):
    return item['document_id'], item['revision_id'], item.get('chunk_id') or item['id']


def main():
    report = read('formal-model-runs-v2.json')
    dataset = (ROOT / 'evaluation/thesis/formal-comparison-v2.json').read_bytes()
    assert hashlib.sha256(dataset).hexdigest() == report['dataset_sha256']
    cases = {case['id']: case for case in json.loads(dataset)['cases']}
    original = read('p11-independent-review-package-v1.json')
    scores = read('p11-independent-human-review-v1.json')['reviews']
    if len(sys.argv) > 1:
        assert json.loads(Path(sys.argv[1]).read_text(encoding='utf-8-sig')) == scores
    runs = report['runs']
    assert len(runs) == len({row['run_id'] for row in runs}) == 120
    assert {(row['case_id'], row['arm']) for row in runs} == {(key, arm) for key in cases for arm in ('constrained','unconstrained')}
    assert len(original) == len(scores) == len({row['review_id'] for row in scores}) == 77
    assert {row['review_id'] for row in original} == {row['review_id'] for row in scores}
    answers = [row for row in runs if row.get('answer')]
    request = dict(selectors=sorted({sku for row in runs for sku in row['selectors']}),
                   revisions=sorted({rev for row in runs for rev in row['selected_revision_ids']}),
                   chunks=sorted({item['chunk_id'] for row in answers for item in row['retrieval']['documents']}))
    result = subprocess.run(['docker','exec','-i','-w','/app/backend','zhanggui-offline-api-1','python','-c',QUERY],
                            input=json.dumps(request).encode(), stdout=subprocess.PIPE, timeout=180, check=True)
    data = json.loads(next(line[7:] for line in result.stdout.splitlines() if line.startswith(b'RESULT=')))
    chunks = {identity(item): item for item in data['chunks']}
    assert len(chunks) == len(data['chunks'])
    package, mapping = [], []
    for old in original:
        row, = [run for run in answers if (run['question'],run['answer']) == (old['question'],old['answer'])
                and list(map(identity,run['citations'])) == list(map(identity,old['citations']))]
        case = cases[row['case_id']]
        selectors = list(filter(None, [case.get('product_selector'),case.get('comparison_selector')]))
        assert selectors == row['selectors'] and case['question'] == row['question']
        allowed = row['selected_revision_ids']
        assert set(allowed) <= set(report['published_revision_ids'])
        assert all(other['selected_revision_ids'] == allowed for other in runs if other['case_id'] == case['id'])
        products = [data['products'][sku] for sku in selectors]
        assert sorted({rev for product in products for rev in product['current_revisions']}) == allowed, case['id']
        scope = dict(products=products, allowed_sources=[dict(document_id=data['revisions'][rev],revision_id=rev) for rev in allowed])
        citations = []
        cited = {identity(item) for item in row['citations']}
        for number, item in enumerate(row['retrieval']['documents'], 1):
            chunk = chunks[identity(item)]
            assert chunk['content'].strip() and (chunk['title'] or chunk['item_name'])
            citations.append(dict(number=number, cited=identity(item) in cited, title=chunk['title'] or chunk['item_name'],
                excerpt=chunk['content'], **{key: chunk[key] for key in ('document_id','revision_id','chunk_id','page_start','page_end')}))
        assert cited <= set(map(identity,citations))
        review_id = 'review-' + secrets.token_hex(16)
        package.append(dict(review_id=review_id, question=row['question'], target_scope=scope, answer_kind=row['answer_kind'],
                            answer=row['answer'], citations=citations, expected_behavior=case['expected_behavior']))
        mapping.append(dict(review_id=review_id, original_review_id=old['review_id'], case_id=case['id'], arm=row['arm'], run_id=row['run_id']))
    assert len({item['run_id'] for item in mapping}) == len(answers)
    secrets.SystemRandom().shuffle(package)
    output = BASE / 'recovered-v2'
    output.mkdir(exist_ok=False)
    for name, records in [('blind-review',package), ('private-mapping',mapping)]:
        (output / (name + '.json')).write_text(json.dumps(records,ensure_ascii=False,indent=2),encoding='utf-8')
    print(len(package), len(chunks), sum(len(item['citations']) for item in package))


if __name__ == '__main__':
    main()
