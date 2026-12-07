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


def continued_profiles(page, grid, table):
    """Recover the two pinned page continuations with open upper table borders."""
    if page.page_number == 3:
        if label(table[0][3]) != 'Информационная безопасность':
            raise ValueError('Unexpected page 3 programme title')
        code = label(page.crop((78, 109, 128, 129)).extract_text())
        if code != '10.03.01':
            raise ValueError('Unexpected page 3 programme code')
        x_start = tuple(cell[0] for cell in grid.rows[1].cells[6:12])
        x_end = grid.rows[1].cells[11][2]
        spans = ((86, 108, None), (115, 154, 2))
    else:
        if len(table) != 2 or table[1][:4] != ['4', '49.03.01', 'Физическая культура', 'Спортивная тренировка']:
            raise ValueError('Unexpected page 6 programme title or code')
        code = table[1][1]
        x_start = tuple(cell[0] for cell in grid.rows[1].cells[3:])
        x_end = grid.rows[1].cells[-1][2]
        spans = ((85, 100, None), (100, 115, 2))

    records = []
    for top, bottom, line in spans:
        profile, *values = (
            label(page.crop((left, top, right, bottom)).extract_text())
            for left, right in zip(x_start, (*x_start[1:], x_end), strict=True)
        )
        if not profile or not any(values):
            raise ValueError(f'Unexpected continuation on page {page.page_number}')
        records.append(dict(programmeCode=code, profile=profile, sourcePage=page.page_number, sourceRow=line,
                            programmeCodeSourceRow=2 if page.page_number == 6 else None,
                            sourceVerticalRange=[top, bottom],
                            cutoffs=dict(zip(COLUMNS, map(score, values), strict=True))))
    return records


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
            if page.page_number in (3, 6):
                continuations = continued_profiles(page, grid, table)
                records.extend(continuations)
                seen.update((row['programmeCode'], row['profile']) for row in continuations)
            if page.page_number == 6:
                continue
            if len(table[0]) != 13:
                raise ValueError(f'Unexpected grid on page {page.page_number}')
            data_start = 2 if page.page_number in (1, 3) else 0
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
                limitations=['Profiles use the explicit programme-code cell or the verified coordinates of an open-border continuation.',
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
