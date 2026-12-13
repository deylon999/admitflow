"""Summarize the committed historical cutoff evidence for KAN-232."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2] / 'ml/data'
INPUTS = (
    'adyg-enrollment/order-1725-2023.json',
    'adyg-enrollment/order-1727-2023.json',
    'adyg-enrollment/order-1737-2023.json',
    'adyg-enrollment/order-1738-2023.json',
    'adyg-enrollment/order-1851-2024.json',
    'adyg-enrollment/order-1853-2024.json',
    'adyg-enrollment/order-1857-2024.json',
    'adyg-enrollment/order-1875-2024.json',
    'adyg-enrollment/order-1876-2024.json',
    'adyg-enrollment/order-1877-2024.json',
    'adyg-enrollment/order-1961-2024.json',
    'adyg-enrollment/order-1963-2024.json',
    'adyg-enrollment/order-1967-2024.json',
    'hse-cutoffs/cutoffs.json',
    'kbsu-cutoffs/passport.json',
    'kbsu-cutoffs/seats-and-cutoffs-2020.json',
    'kbsu-cutoffs/cutoffs-2024.json',
    'nstu-cutoffs/cutoffs.json',
    'omgpu-cutoffs/cutoffs.json',
    'rudn-cutoffs/cutoffs.json',
)


def years(artifact):
    if 'year' in artifact:
        return {artifact['year']}
    if 'campaigns' in artifact:
        return {campaign['year'] for campaign in artifact['campaigns']}
    if 'records' in artifact:
        return {record['year'] for record in artifact['records']}
    return {campaign['year'] for campaign in artifact['coverage']}


def build():
    inputs = []
    by_university = defaultdict(set)
    for filename in INPUTS:
        raw = (ROOT / filename).read_bytes()
        artifact = json.loads(raw)
        if artifact['trainingEligibleRows'] != 0:
            raise ValueError(f'{filename} needs a dated group-level eligibility review')
        campaigns = years(artifact)
        if not campaigns or any(type(year) is not int or not 2000 <= year <= 2100 for year in campaigns):
            raise ValueError(f'Unexpected campaign in {filename}')
        university = artifact['universityId']
        by_university[university].update(campaigns)
        inputs.append(dict(path=filename, sha256=sha256(raw).hexdigest(),
                           universityId=university, campaigns=sorted(campaigns),
                           limitations=artifact['limitations']))

    by_year = Counter(year for campaigns in by_university.values() for year in campaigns)
    report = dict(universitiesWithPublishedCutoffEvidence=len(by_university),
                  distinctUniversityCampaigns=sum(by_year.values()),
                  universitiesByCampaign=dict(sorted(by_year.items())),
                  universities=[dict(universityId=uid, campaigns=sorted(campaigns))
                                for uid, campaigns in sorted(by_university.items())],
                  verifiedTrainingGroups=0,
                  scope='Committed university cutoff pilots with original evidence. '
                        'University monitoring aggregates are excluded from this report.',
                  inputs=inputs)
    return (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    output = ROOT / 'historical-cutoff-passport.json'
    body = build()
    if args.check:
        if output.read_bytes() != body:
            parser.exit(1, 'Published historical cutoff passport is out of date\n')
    else:
        output.write_bytes(body)


if __name__ == '__main__':
    main()
