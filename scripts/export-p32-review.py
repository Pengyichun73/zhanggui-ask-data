import hashlib
import json
import runpy
import secrets
import subprocess
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    base = root / '.deploy/p26-p32'
    report = json.loads((base / 'formal-verified.json').read_bytes())
    retrieval = json.loads((base / 'ablation.json').read_bytes())
    dataset = (root / 'evaluation/thesis/formal-comparison-v2.json').read_bytes()
    cases = {case['id']: case for case in json.loads(dataset)['cases']}
    runs = report['runs']
    assert len(cases) == 60 and len(runs) == 120 and len(retrieval['runs']) == 300
    assert {(run['case_id'], run['arm']) for run in runs} == {(case, arm) for case in cases for arm in ('constrained', 'unconstrained')}
    assert report['snapshot_verified'] and retrieval['snapshot_verified']
    assert report['dataset_sha256'] == retrieval['dataset_sha256'] == hashlib.sha256(dataset).hexdigest()
    assert set(report['published_revision_ids']) == set(retrieval['published_revisions'])
    query = runpy.run_path(str(root / 'scripts/recover-formal-review.py'))['QUERY']
    request = dict(selectors=sorted({sku for run in runs for sku in run['selectors']}),
                   revisions=report['published_revision_ids'], chunks=[])
    result = subprocess.run(['docker', 'exec', '-i', '-w', '/app/backend', 'zhanggui-offline-api-1', 'python', '-c', query],
                            input=json.dumps(request).encode(), stdout=subprocess.PIPE, timeout=180, check=True)
    data = json.loads(next(line[7:] for line in result.stdout.splitlines() if line.startswith(b'RESULT=')))
    answers, mapping, scopes = [], [], {}
    for run in runs:
        case = cases[run['case_id']]
        selectors = list(filter(None, [case.get('product_selector'), case.get('comparison_selector')]))
        assert selectors == run['selectors'] and case['question'] == run['question']
        products = [data['products'][sku] for sku in selectors]
        allowed = sorted({revision for product in products for revision in product['current_revisions']})
        assert allowed == run['selected_revision_ids'], case['id']
        scope = dict(products=products, allowed_sources=[dict(document_id=data['revisions'][revision], revision_id=revision) for revision in allowed])
        scopes[case['id']] = scope
        if not run.get('answer'):
            continue
        cited = {(item['number'], item['document_id'], item['revision_id'], item['id']) for item in run['citations']}
        evidence = run['evidence']
        assert [item['number'] for item in evidence] == list(range(1, len(evidence) + 1))
        keys = [(item['number'], item['document_id'], item['revision_id'], item['chunk_id']) for item in evidence]
        assert cited <= set(keys) and all(data['revisions'][item['revision_id']] == item['document_id'] for item in evidence)
        review_id = secrets.token_hex(16)
        answers.append(dict(review_id=review_id, question=case['question'], target_scope=scope, expected_behavior=case['expected_behavior'],
                            answer_kind=run['answer_kind'], answer=run['answer'], citations=[dict(item, cited=key in cited) for item, key in zip(evidence, keys)]))
        mapping.append(dict(review_id=review_id, **{key: run[key] for key in ('run_id', 'arm', 'case_id')}))
    pool = retrieval['relevance_review']
    assert len({item['review_id'] for item in pool}) == len(pool)
    relevance = [dict({key: value for key, value in item.items() if key != 'case_id'}, target_scope=scopes[item['case_id']],
                      expected_behavior=cases[item['case_id']]['expected_behavior']) for item in pool]
    for rows in (answers, relevance):
        secrets.SystemRandom().shuffle(rows)
    output = base / 'review-v1'
    output.mkdir(exist_ok=False)
    for name, rows in [('blind-review', answers), ('retrieval-blind', relevance), ('private-mapping', mapping)]:
        with (output / (name + '.json')).open('x', encoding='utf8') as stream:
            json.dump(rows, stream, ensure_ascii=False, indent=2)
    print(len(answers), len(relevance), len(scopes))


if __name__ == '__main__':
    main()
