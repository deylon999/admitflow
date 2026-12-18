"""Rank KAN-227 pilot candidates from the committed national inventory output.

Read-only: no network, no source registration. The score is a prioritisation
heuristic for human review, never an attestation claim.
"""
import argparse
from collections import Counter
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def candidate_score(row):
    score = 0
    reasons = []
    if row.get('reviewedProfiles'):
        score += 100
        reasons.append('reviewed-profile')
    links = row.get('candidateLinks') or []
    if any(link.get('score') == 100 for link in links):
        score += 50
        reasons.append('list-label-link')
    if any(link.get('score') == 90 for link in links):
        score += 40
        reasons.append('list-path-link')
    if links:
        score += 10
        reasons.append('admissions-link')
    hints = set(row.get('formatHints') or [])
    if 'spreadsheet-links' in hints:
        score += 20
        reasons.append('spreadsheet-link')
    if 'pdf-links' in hints:
        score += 10
        reasons.append('pdf-link')
    if 'bitrix-assets' in hints:
        score += 5
        reasons.append('bitrix')
    if 'javascript-shell' in hints:
        score -= 20
        reasons.append('javascript-shell')
    if row.get('state') in ('discovered', 'reviewed'):
        score += 10
        reasons.append(row['state'])
    if row.get('error'):
        score -= 20
        reasons.append('error:' + str(row['error']))
    return score, reasons


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'test-results/kan227-national-inventory.json')
    parser.add_argument('--output', type=Path, default=ROOT / 'test-results/kan227-pilot-candidates.json')
    parser.add_argument('--limit', type=int, default=50)
    args = parser.parse_args()
    report = json.loads(args.input.read_text(encoding='utf-8'))
    if report.get('format') != 'admitflow-kan227-national-inventory-v1':
        raise SystemExit('Unsupported inventory format')
    candidates = []
    for row in report.get('institutions', []):
        score, reasons = candidate_score(row)
        if not row.get('candidateLinks') and not row.get('reviewedProfiles'):
            continue
        candidates.append(dict(
            ogrn=row['ogrn'], registryId=row.get('registryId'), name=row['name'],
            region=row.get('region'), requestedUrl=row.get('requestedUrl'),
            state=row.get('state'), score=score, reasons=reasons,
            formatHints=row.get('formatHints', []),
            reviewedProfiles=row.get('reviewedProfiles', []),
            candidateLinks=(row.get('candidateLinks') or [])[:5],
        ))
    candidates.sort(key=lambda row: (-row['score'], row['name'], row['ogrn']))
    candidates = candidates[:args.limit]
    output = dict(
        format='admitflow-kan227-pilot-candidates-v1',
        input=str(args.input),
        generatedFrom=report.get('generatedAt'),
        counts=dict(sorted(Counter(row['state'] for row in candidates).items())),
        limit=args.limit,
        candidates=candidates,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps({key: value for key, value in output.items() if key != 'candidates'}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
