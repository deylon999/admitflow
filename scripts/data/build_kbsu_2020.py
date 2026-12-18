"""Reproduce the official KBSU 2020 full-time budget seat and score ranges."""
import argparse
from hashlib import sha256
import io
import json
from pathlib import Path
import re

import pdfplumber


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/kbsu-cutoffs'
DIGEST = '2377ea6be65c1f3d3a2a12d25b7de0c585a8962487deabbb9c1e76781910d12e'
URL = (
    'https://pk.kbsu.ru/wp-content/uploads/'
    '%D0%9A%D0%BE%D0%BB%D0%B8%D1%87%D0%B5%D1%81%D1%82%D0%B2%D0%BE-%D0%BC%D0%B5%D1%81%D1%82-'
    '%D0%B8-%D0%BF%D1%80%D0%BE%D1%85%D0%BE%D0%B4%D0%BD%D1%8B%D0%B5-'
    '%D0%B1%D0%B0%D0%BB%D0%BB%D1%8B-2020-%D0%B3.pdf'
)
SCOPE = 'КОЛИЧЕСТВО МЕСТ и ПРОХОДНЫЕ БАЛЛЫ в 2020 году'
CATEGORIES = ('totalBudget', 'specialQuota', 'targetQuota')


def number(value):
    if not value:
        return None
    if not re.fullmatch(r'[0-9]{1,3}', value):
        raise ValueError(f'Unexpected numeric cell: {value!r}')
    return int(value)


def extract(body):
    if sha256(body).hexdigest() != DIGEST:
        raise ValueError('Original SHA-256 mismatch')
    with pdfplumber.open(io.BytesIO(body)) as pdf:
        tables = []
        for page in pdf.pages:
            table, = page.extract_tables()
            if any(len(row) != 9 for row in table):
                raise ValueError('Unexpected grid width')
            tables.append(table)

    first = tables[0]
    if (first[0][0] != SCOPE or first[2][3] != '2020'
            or first[3][3::2] != ['Контрольные цифры приёма\n(с учетом доп. мест)',
                                   'в т.ч. особая квота', 'в т.ч. целевая квота']
            or first[4][3:] != ['макс. баллы', 'мин. баллы'] * 3 or first[5][3] != 'ОФО, бюджет'):
        raise ValueError('Unexpected campaign, form or funding columns')

    records = []
    positions = iter(str(value) for value in range(1, 53) if value not in {13, 24, 46})
    for page, table in enumerate(tables, start=1):
        grid = iter(enumerate(table[6:] if page == 1 else table, start=7 if page == 1 else 1))
        for line, row in grid:
            position, code, name = row[:3]
            if not code and not name and not any(row[3:]) and position and position.startswith(
                ('Институт ', 'Медицинский ', 'Социально-гуманитарный ')
            ):
                continue
            if (position != next(positions, None) or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code or '')
                    or not name or any(row[4::2])):
                raise ValueError(f'Unexpected programme on page {page}, row {line}')
            _, scores = next(grid)
            if any(scores[:3]):
                raise ValueError(f'Expected score row on page {page}, row {line + 1}')
            metrics = {}
            for category, seats, maximum, minimum in zip(CATEGORIES, row[3::2], scores[3::2], scores[4::2], strict=True):
                seats, maximum, minimum = map(number, (seats, maximum, minimum))
                if (maximum is None) != (minimum is None) or (maximum is not None and maximum < minimum):
                    raise ValueError(f'Invalid range on page {page}, row {line + 1}')
                metrics[category] = dict(publishedSeats=seats, minScore=minimum, maxScore=maximum)

            records.append(dict(programmeCode=code, programme=' '.join(name.split()), sourcePage=page,
                                sourceRow=line, publishedRowNumber=int(position), metrics=metrics))

    if next(positions, None) is not None:
        raise ValueError('Unexpected number of programmes')
    return dict(universityId='miccedu-85', year=2020, studyForm='full-time', funding='budget',
                source=dict(url=URL, sha256=DIGEST), records=records,
                coverage=dict(programmeRows=len(records),
                              numberingGaps=[13, 24, 46],
                              publishedRanges={c: sum(r['metrics'][c]['minScore'] is not None for r in records)
                                               for c in CATEGORIES}),
                trainingEligibleRows=0,
                limitations=['The KCP column is the published budget total including additional places.',
                             'The table does not give competition-group IDs or point-in-time release dates.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    published = ROOT / 'seats-and-cutoffs-2020.json'
    data = extract((ROOT / 'originals' / f'{DIGEST}.pdf').read_bytes())
    encoded = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if published.read_bytes() != encoded:
            parser.exit(1, 'Published artefact differs from the original\n')
    else:
        published.write_bytes(encoded)


if __name__ == '__main__':
    main()
