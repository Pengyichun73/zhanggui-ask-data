import argparse
import hashlib
import json
import math
from collections import Counter
from pathlib import Path
from statistics import mean


DIMENSIONS = ('factual_correctness', 'evidence_support', 'scope_correctness', 'refusal_and_boundary')
GRADES = ('pass', 'partial', 'fail', 'not_applicable')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def index(rows, key, count):
    result = {row[key]: row for row in rows}
    require(len(result) == len(rows) == count, f'Invalid or duplicate {key}')
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('review', type=Path)
    parser.add_argument('--root', type=Path, default=Path('.deploy/p11-formal-model'))
    parser.add_argument('--p32', action='store_true')
    args = parser.parse_args()
    if args.p32:
        args.root = Path('.deploy/p26-p32')
    package = args.root / ('review-v1' if args.p32 else 'recovered-v2')
    paths = [args.root / ('formal-verified.json' if args.p32 else 'formal-model-runs-v2.json'), package / 'blind-review.json',
             package / 'private-mapping.json', args.review]
    sources = [path.read_bytes() for path in paths]
    report, blind, mapping = [json.loads(source) for source in sources[:3]]
    scores = json.loads(sources[-1].decode('utf-8-sig').replace('\u200b', ''))
    runs = index(report['runs'], 'run_id', 120)
    arms = ('unconstrained', 'constrained')
    cases = {row['case_id'] for row in runs.values()}
    require(len(cases) == 60 and {(row['case_id'], row['arm']) for row in runs.values()}
            == {(case, arm) for case in cases for arm in arms}, 'Invalid pairs')
    answered = {key for key, row in runs.items() if row.get('answer')}
    require(set(index(mapping, 'run_id', len(answered))) == answered, 'Answer coverage mismatch')
    records = index(blind, 'review_id', len(answered))
    reviews = index(scores, 'review_id', len(answered))
    require(records.keys() == reviews.keys() == index(mapping, 'review_id', len(answered)).keys(), 'Wrong review set')
    joined = []
    for link in mapping:
        run = runs[link['run_id']]
        review = reviews[link['review_id']]
        record = records[link['review_id']]
        if args.p32:
            require(report['snapshot_verified'] and record['citations'] == [
                dict(item, cited=any(citation['number'] == item['number'] for citation in run['citations']))
                for item in run['evidence']], 'Evidence mismatch')
            require(sorted(source['revision_id'] for source in record['target_scope']['allowed_sources'])
                    == run['selected_revision_ids'], 'Scope mismatch')
        require(all(run[field] == link[field] for field in ('case_id', 'arm')) and
                all(run[field] == record[field] for field in ('question', 'answer', 'answer_kind')), 'Identity mismatch')
        require(all(review[field] in GRADES for field in DIMENSIONS) and review['remark'].strip(), 'Invalid review')
        joined.append({**review, **{key: link[key] for key in ('case_id', 'arm', 'run_id')}})
    result = {'sha256': {path.name: hashlib.sha256(source).hexdigest() for path, source in zip(paths, sources)}}
    for arm in arms:
        group = [row for row in runs.values() if row['arm'] == arm]
        times = sorted(row['elapsed_ms'] for row in group)
        subset = [row for row in joined if row['arm'] == arm]
        stats = dict(status=Counter(row['status'] for row in group), reviewed=len(subset),
                     mean_ms=round(mean(times), 2), p95_ms=times[math.ceil(len(times)*0.95)-1])
        for field in DIMENSIONS:
            counts = Counter(row[field] for row in subset)
            total = len(subset) - counts['not_applicable']
            stats[field] = {**{grade: counts[grade] for grade in GRADES}, 'applicable': total,
                            'pass_pct': round(100 * counts['pass'] / total, 2) if total else None}
        result[arm] = stats
    paired = {(row['case_id'], row['arm']): row for row in joined}
    result['paired'] = {}
    for field in DIMENSIONS:
        eligible = [case for case in cases if all(paired.get((case, arm), {}).get(field)
                    in GRADES[:3] for arm in arms)]
        result['paired'][field] = dict(applicable=len(eligible), **{
            arm: sum(paired[case, arm][field] == 'pass' for case in eligible) for arm in arms})
    target = package / 'reviewed-paired'
    target.mkdir(exist_ok=True)
    for name, data in [('private-results', joined), ('summary', result)]:
        path = target / (name + '.json')
        content = json.dumps(data, ensure_ascii=False, indent=2) + '\n'
        if path.exists():
            require(path.read_text('utf8') == content, 'Existing review differs')
        else:
            with path.open('x', encoding='utf8') as output:
                output.write(content)
    print(json.dumps(result['paired']))


if __name__ == '__main__':
    main()
