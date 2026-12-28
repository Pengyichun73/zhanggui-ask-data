import json
import secrets
from pathlib import Path


base = Path(__file__).resolve().parents[1] / '.deploy/p26-p32'
report = json.loads((base / 'formal-verified.json').read_bytes())
cases = {item['question']: item for item in json.loads((base / 'review-v1/blind-review.json').read_bytes())}
records, mapping = [], []
for run in report['runs']:
    if run['status'] != 'short_circuit':
        continue
    case = cases[run['question']]
    scope = case['target_scope']
    assert sorted(item['revision_id'] for item in scope['allowed_sources']) == run['selected_revision_ids']
    assert [item['product_id'] for item in scope['products']] == run['selectors']
    evidence = run.get('evidence', [])
    assert all(item['revision_id'] in run['selected_revision_ids'] for item in evidence)
    review_id = secrets.token_hex(16)
    records.append(dict(review_id=review_id, question=run['question'], target_scope=scope,
                        expected_behavior=case['expected_behavior'], evidence=evidence,
                        decision=None, remark=''))
    mapping.append(dict(review_id=review_id, run_id=run['run_id'], case_id=run['case_id'], reason=run['reason']))
assert report['snapshot_verified'] and len(records) == 37
secrets.SystemRandom().shuffle(records)
for name, rows in [('boundary-blind', records), ('boundary-private', mapping)]:
    with (base / 'review-v1' / (name + '.json')).open('x', encoding='utf8') as output:
        json.dump(rows, output, ensure_ascii=False, indent=2)
print(len(records), sum(bool(record['evidence']) for record in records))
