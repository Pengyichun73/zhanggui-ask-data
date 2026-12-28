import argparse
import json
from collections import Counter
from pathlib import Path

from importlib.util import module_from_spec, spec_from_file_location


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('review', type=Path)
    args = parser.parse_args()
    base = Path(__file__).resolve().parents[1] / '.deploy/p26-p32'
    package = base / 'review-v1'
    report = json.loads((base / 'formal-verified.json').read_bytes())
    runs = {row['run_id']: row for row in report['runs'] if row['status'] == 'short_circuit'}
    if not report['snapshot_verified'] or len(runs) != 37:
        raise ValueError('Invalid experiment')
    indexed = []
    for path in (package / 'boundary-blind.json', package / 'boundary-private.json', args.review):
        rows = json.loads(path.read_text(encoding='utf-8-sig'))
        entries = {row['review_id']: row for row in rows}
        if len(entries) != len(rows) or len(entries) != len(runs):
            raise ValueError('Incomplete or duplicate review IDs')
        indexed.append(entries)
    blind, mapping, scores = indexed
    if not (blind.keys() == mapping.keys() == scores.keys()) or {row['run_id'] for row in mapping.values()} != runs.keys():
        raise ValueError('Review set mismatch')
    totals = Counter()
    groups = {}
    for key, link in mapping.items():
        run, record, score = runs[link['run_id']], blind[key], scores[key]
        if (link['case_id'] != run['case_id'] or link['reason'] != run['reason'] or record['question'] != run['question']
                or record['evidence'] != run.get('evidence', []) or sorted(source['revision_id'] for source in
                record['target_scope']['allowed_sources']) != run['selected_revision_ids']):
            raise ValueError('Evidence mismatch')
        decision = score['decision']
        if decision not in ('appropriate', 'over_refusal', 'uncertain') or not score['remark'].strip():
            raise ValueError('Invalid decision or missing remark')
        totals[decision] += 1
        groups.setdefault(run['group'], Counter())[decision] += 1
    applicable = totals['appropriate'] + totals['over_refusal']
    print(json.dumps(dict(total=len(runs), decisions=totals, groups=groups, applicable=applicable,
                          over_refusal_pct=round(100 * totals['over_refusal'] / applicable, 2) if applicable else None)))


if __name__ == '__main__':
    main()
