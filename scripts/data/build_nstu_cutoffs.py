"""Rebuild the official NSTU 2025 admissions score evidence."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/nstu-cutoffs'
DIGEST = '72d7f92d040a24efa0dce190b2a5a4cc77696b314f3d95ef983a910ed70fff8d'
URL = 'https://www.nstu.ru/entrance/enrollment_campaign/passing_score_bachelor'
FORMS = {'очная форма': 'full-time', 'очно-заочная форма': 'part-time', 'заочная форма': 'extramural'}
FUNDING = {'Бюджет:': 'budget', 'Контракт:': 'contract'}


def extract(raw):
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError('Original SHA-256 mismatch')
    document = BeautifulSoup(raw, 'html.parser')
    if [h.get_text(' ', strip=True) for h in document.select('h1')] != [
        'Проходные баллы 2025: бакалавриат и специалитет',
    ]:
        raise ValueError('Unexpected campaign heading')
    records = []
    seen = set()
    for line, row in enumerate(document.select('.tablelike__table-body > .tablelike__table-row'), 1):
        code_cell, programme_cell, score_cell = row.select(':scope > .tablelike__table-cell')
        code = code_cell.get_text(strip=True)
        if not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code):
            raise ValueError(f'Unexpected programme code in row {line}')
        name = programme_cell.select_one('.mobile-highlight').get_text(' ', strip=True)
        form = FORMS[programme_cell.select_one('.text-gray').get_text(' ', strip=True)]
        profiles = [dict(name=a.get_text(' ', strip=True), url=a['href'])
                    for a in programme_cell.select('a[href]')]
        if not name or not profiles or any(not p['name'] or urlsplit(p['url']).hostname != 'www.nstu.ru' for p in profiles):
            raise ValueError(f'Unexpected profile reference in row {line}')
        key = code, form, tuple(p['url'] for p in profiles)
        if key in seen:
            raise ValueError(f'Ambiguous programme row {line}')
        seen.add(key)
        cutoffs = dict.fromkeys(FUNDING.values())
        for heading in score_cell.select('.text-gray'):
            label = heading.get_text(' ', strip=True)
            if label == 'Бюджет, средний балл:':
                continue
            category = FUNDING[label]
            value = heading.parent.get_text(' ', strip=True).removeprefix(label).strip()
            if cutoffs[category] is not None or not re.fullmatch(r'[1-9][0-9]{1,2}', value):
                raise ValueError(f'Unexpected cutoff in row {line}')
            cutoffs[category] = int(value)
        records.append(dict(programmeCode=code, programme=name, profiles=profiles, studyForm=form,
                            competitionGroupId=None, sourceRow=line, cutoffs=cutoffs))

    if len(records) != 98:
        raise ValueError('Unexpected number of published programme rows')
    return dict(universityId='miccedu-177', year=2025, source=dict(url=URL, sha256=DIGEST),
                coverage=dict(programmeRows=len(records), byForm=dict(sorted(Counter(r['studyForm'] for r in records).items())),
                              publishedCutoffs={c: sum(r['cutoffs'][c] is not None for r in records) for c in FUNDING.values()}),
                records=records, trainingEligibleRows=0,
                limitations=['Scores are reported for an entire source row including any listed profiles.',
                             'Group IDs, quota breakdown and point-in-time publication dates are absent.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    result = extract((ROOT / f'{DIGEST}.html').read_bytes())
    body = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode()
    output = ROOT / 'cutoffs.json'
    if args.check:
        if output.read_bytes() != body:
            parser.exit(1, 'Published NSTU cutoffs are out of date\n')
    else:
        output.write_bytes(body)


if __name__ == '__main__':
    main()
