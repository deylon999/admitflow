"""Reproduce the KBSU 2024 score rows with explicit programme and profile identity."""
import argparse
from collections import Counter
import hashlib
import io
import json
from pathlib import Path
import re

import pdfplumber


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/kbsu-cutoffs'
DIGEST = '71eb2648a0d4f10cb2f8994cf10a49965a3f0a78e6475db067939a7459b69fe3'
URL = (
    'https://pk.kbsu.ru/wp-content/uploads/'
    '%D0%9F%D1%80%D0%BE%D1%85%D0%BE%D0%B4%D0%BD%D1%8B%D0%B5_%D0%B1%D0%B0%D0%BB%D0%BB%D1%8B_2024_'
    '%D0%BE%D1%87%D0%BD%D0%B0%D1%8F_%D1%84%D0%BE%D1%80%D0%BC%D0%B0_'
    '%D0%BE%D0%B1%D1%83%D1%87%D0%B5%D0%BD%D0%B8%D1%8F_%D0%B1%D0%B0%D0%BA_%D1%81%D0%BF%D0%B5%D1%86.pdf'
)
COLUMNS = dict(general='ОСНОВНОЙ ПРИЕМ', special='ОСОБАЯ КВОТА', separate='ОТДЕЛЬНАЯ КВОТА',
               target='ЦЕЛЕВОЙ ПРИЕМ', contract='КОНТРАКТ')


def label(value):
    return ' '.join((value or '').split())


def score(value):
    if not value:
        return None
    if not re.fullmatch(r'[1-9][0-9]{1,2}', value):
        raise ValueError(f'Unexpected score: {value!r}')
    return int(value)


def extract(raw):
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError('Original SHA-256 mismatch')
    records = []
    skipped = Counter()
    seen = set()
    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        heading = label(pdf.pages[0].extract_text())
        if ('Проходные баллы в КБГУ' not in heading or 'в 2024 году (очная форма обучения)' not in heading
                or 'бакалавриата и программам специалитета' not in heading):
            raise ValueError('Unexpected campaign heading')
        for page in pdf.pages:
            grid, = (t for t in page.find_tables() if len(t.rows[0].cells) > 1)
            table = grid.extract()
            if page.page_number == 1 and tuple(map(label, table[1][7:12])) != tuple(COLUMNS.values()):
                raise ValueError('Unexpected funding and quota columns')
            if len(table[0]) != 13:
                skipped['page_with_different_grid'] += 1
                continue
            data_start = 2 if page.page_number == 1 else 0
            code_cells = []
            for line, row in enumerate(table[data_start:], start=data_start + 1):
                position, _, code = map(label, row[:3])
                bounds = grid.rows[line - 1].cells[2]
                if position.isdecimal() and re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) and bounds:
                    code_cells.append((line, code, bounds[1], bounds[3]))
            for line, row in enumerate(table[data_start:], start=data_start + 1):
                profile = label(row[6])
                values = list(map(label, row[7:12]))
                if not any(values):
                    continue
                bounds = grid.rows[line - 1].cells[6]
                if not profile or bounds is None:
                    skipped['score_row_without_explicit_identity'] += 1
                    continue
                matches = [(anchor, code) for anchor, code, top, bottom in code_cells
                           if top <= bounds[1] and bounds[3] <= bottom]
                if len(matches) != 1:
                    skipped['score_row_without_explicit_identity'] += 1
                    continue
                code_row, code = matches[0]
                if (code, profile) in seen:
                    raise ValueError(f'Ambiguous profile on page {page.page_number}, row {line}')
                seen.add((code, profile))
                records.append(dict(programmeCode=code, profile=profile, sourcePage=page.page_number,
                                    sourceRow=line, programmeCodeSourceRow=code_row, cutoffs=dict(zip(COLUMNS, map(score, values), strict=True))))

    return dict(universityId='miccedu-85', year=2024, studyForm='full-time',
                source=dict(url=URL, sha256=DIGEST), records=records,
                coverage=dict(profileRows=len(records),
                              publishedScores={c: sum(r['cutoffs'][c] is not None for r in records) for c in COLUMNS},
                              exclusions=dict(skipped)),
                trainingEligibleRows=0,
                limitations=['A profile must be contained in a single explicit programme-code cell on the same PDF page.',
                             'The table does not give competition-group IDs or point-in-time release dates.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    output = ROOT / 'cutoffs-2024.json'
    result = extract((ROOT / 'originals' / f'{DIGEST}.pdf').read_bytes())
    encoded = (json.dumps(result, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if output.read_bytes() != encoded:
            parser.exit(1, 'Published artefact differs from the original\n')
    else:
        output.write_bytes(encoded)


if __name__ == '__main__':
    main()
