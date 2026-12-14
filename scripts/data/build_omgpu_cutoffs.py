"""Reproduce the 2026 Omsk State Pedagogical University cutoff pilot."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/omgpu-cutoffs'
URL = 'https://omgpu.ru/prohodnye-bally'
SHA256 = '67d9db343ba2ce75f412c10f2c7ba16b9ea631f62ea158c81c905dc602ed8a4b'
UNIVERSITY = 'miccedu-182'
FORMS = {'очную': 'full-time', 'заочную': 'extramural'}
HEADER = (
    'Направленность (профиль)', 'Количество бюджетных мест', 'Конкурс по заявлениям',
    'Проходной балл на основные места', 'Проходной балл на места в рамках целевой квоты',
    'Проходной балл на места в рамках особой квоты',
    'Проходной балл на места за счет средств физических и (или) юридических лиц',
)


def number(value):
    if value == '-':
        return None
    if not re.fullmatch(r'[0-9]{1,4}', value):
        raise ValueError(f'Unexpected published value {value!r}')
    return int(value)


def cells(row):
    return tuple(' '.join(cell.stripped_strings) for cell in row.find_all(['td', 'th'], recursive=False))


def build(raw):
    if sha256(raw).hexdigest() != SHA256:
        raise ValueError('Original SHA-256 mismatch')
    document = BeautifulSoup(raw, 'html.parser')
    headings = {' '.join(heading.stripped_strings): heading for heading in document.select('h2, h3')}
    records, coverage = [], []
    tables = set()
    for label, form in FORMS.items():
        heading = headings[f'Проходные баллы в ОмГПУ на {label} форму обучения в 2026 году (бакалавриат)']
        table = heading.find_next('table')
        if table is None or id(table) in tables:
            raise ValueError(f'Missing distinct table for {form}')
        tables.add(id(table))
        header, *rows = table.select('tr')
        if cells(header) != HEADER:
            raise ValueError(f'Unexpected cutoff columns for {form}')
        faculty = None
        seen = set()
        published = 0
        for line, row in enumerate(rows, start=2):
            values = cells(row)
            if len(values) == 1 and row.find(['td', 'th']).get('colspan') == '7':
                faculty = values[0]
                continue
            if len(values) != len(HEADER) or not faculty:
                raise ValueError(f'Unexpected cutoff row for {form}, row {line}')
            title, budget, _, *scores = values
            if not title or (faculty, title) in seen:
                raise ValueError(f'Ambiguous profile for {form}, row {line}')
            seen.add((faculty, title))
            cutoffs = dict(zip(('general', 'target', 'special', 'contract'), map(number, scores), strict=True))
            published += sum(value is not None for value in cutoffs.values())
            records.append(dict(profile=title, faculty=faculty, studyForm=form, level='bachelor',
                                programmeCode=None, competitionGroupId=None, budgetSeats=number(budget),
                                cutoffScores=cutoffs, sourceRow=line))
        coverage.append(dict(studyForm=form, profileRows=len(seen), publishedCutoffs=published))
    report = dict(universityId=UNIVERSITY, year=2026, source=dict(url=URL, sha256=SHA256),
                  coverage=coverage, trainingEligibleRows=0,
                  limitations=['The source is one university and one campaign.',
                               'Competition group IDs, programme codes and point-in-time publication dates are absent.'],
                  records=records)
    return (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    output = ROOT / 'cutoffs.json'
    body = build((ROOT / f'{SHA256}.html').read_bytes())
    if args.check:
        if body != output.read_bytes():
            parser.exit(1, 'Published artefact differs from the original\n')
    else:
        output.write_bytes(body)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
