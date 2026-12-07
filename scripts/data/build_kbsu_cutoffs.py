"""Rebuild the KAN-232 pilot from pinned official KBSU cutoff tables."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import io
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2] / 'ml/data/kbsu-cutoffs'
UNIVERSITY = 'miccedu-85'
ROW = re.compile(r'^(\d{2}\.0[35]\.\d{2})\s+(.+)$')
SECTION = re.compile(r'^ {12,}(?:Институт|Медицинская|Медицинский|Социально-гуманитарный)\b')
SCORE = re.compile(r'(?<!\S)\d{2,3}(?!\S)')
COLUMNS = {
    2022: ((59, 72, 82, 89, None), ('budget', 'special', 'target', 'special_2022')),
    2023: ((57, 68, 78, 87, None), ('budget', 'special', 'target', 'separate')),
    2025: ((77, 91, 103, 114, 125, None), ('budget', 'special', 'separate', 'target', 'contract')),
}
FIELDS = ('university_id', 'year', 'code', 'title', 'study_form', 'funding', 'quota',
          'published_column', 'cutoff_score', 'source_url', 'source_sha256', 'source_line')


def parse_layout(layout, source):
    year = source['year']
    positions, labels = COLUMNS[year]
    lines = layout.splitlines()
    heading = ' '.join(' '.join(lines[:8]).split())
    if (f'в {year} году (очная форма обучения)' not in heading or 'Проходные баллы в КБГУ' not in heading
            or 'бакалавриата' not in heading or 'специалитета' not in heading):
        raise ValueError(f'Unexpected KBSU heading for {year}')
    expected = {
        2022: ('Бюджет', 'Особая', 'Целевая', 'Спец.'),
        2023: ('Бюджет', 'Особая', 'Целевая', 'Отдельная'),
        2025: ('Бюджет', 'Особая', 'Отдельная', 'Целевая', 'Контракт'),
    }[year]
    header_end = 9 if year == 2022 else 8
    header_positions = (59, 74, 84, 95, None) if year == 2022 else positions
    for column, left, right in zip(expected, header_positions, header_positions[1:]):
        if column not in ' '.join(line[left:right] for line in lines[3:header_end]):
            raise ValueError(f'Unexpected KBSU column {column} for {year}')

    programmes = []
    current = None
    for number, line in enumerate(lines[header_end:], start=header_end + 1):
        if not line.strip():
            continue
        if SECTION.search(line):
            current = None
            continue
        first_score = SCORE.search(line, positions[0])
        delimiter = first_score.start() if first_score else len(line)
        name, score_tail = line[:delimiter].strip(), line[delimiter:]
        score_layout = ' ' * delimiter + score_tail
        scores = [score_layout[left:right].strip() for left, right in zip(positions, positions[1:])]
        if any(value and not re.fullmatch(r'\d{2,3}', value) for value in scores):
            raise ValueError(f'Invalid cutoff column in {year}, line {number}')
        if year == 2022 and name == 'Педагогическое образование (Начальное образование':
            # This title starts on the line above its programme code in the original.
            continue
        match = ROW.fullmatch(name)
        if match:
            title = match[2]
            if year == 2022 and title == 'и детская робототехника)':
                previous = lines[number - 2].strip()
                if previous != 'Педагогическое образование (Начальное образование':
                    raise ValueError('Missing KBSU robotics title prefix')
                title = previous + ' ' + title
            current = dict(code=match[1], title=title, line=number, scores=[''] * len(labels))
            programmes.append(current)
        elif current is None:
            raise ValueError(f'Unexpected KBSU row in {year}, line {number}')
        elif name:
            current['title'] += ' ' + name
        for index, value in enumerate(scores):
            if value:
                if current['scores'][index]:
                    raise ValueError(f'Repeated cutoff in {year}, line {number}')
                current['scores'][index] = value

    return programme_records(programmes, source, labels)


def parse_grid_2021(raw, source):
    import pdfplumber

    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        page, = pdf.pages
        heading = ' '.join(page.extract_text().split())
        if ('Проходные баллы в КБГУ на бюджетные места' not in heading
                or 'в 2021 году (очная форма обучения)' not in heading
                or 'бакалавриата и программам специалитета' not in heading):
            raise ValueError('Unexpected KBSU heading for 2021')
        table, = page.extract_tables()

    header, *rows = table
    if tuple(' '.join(cell.split()) for cell in header) != (
        'Код НП/С', 'Наименование направления подготовки (специальности)', 'Кол-во баллов (Бюджет)',
        'Кол-во баллов (Особая квота)', 'Кол-во баллов (Целевая квота)',
    ):
        raise ValueError('Unexpected KBSU columns for 2021')
    programmes = []
    for line, (code, title, *scores) in enumerate(rows, start=2):
        if title is None and not any(scores) and code.startswith(('Институт ', 'Медицинский ', 'Социально-гуманитарный ')):
            continue
        if not code or not re.fullmatch(r'\d{2}\.0[35]\.\d{2}', code) or not title or len(scores) != 3:
            raise ValueError(f'Unexpected KBSU grid row {line}')
        if code == '31.05.02' and scores[2] == '217 / 183':
            scores[2] = ''
        scores = ['' if value in {'', '-', '--'} else value for value in scores]
        if any(value is None or value and not re.fullmatch(r'\d{2,3}', value) for value in scores):
            raise ValueError(f'Unexpected KBSU score in grid row {line}')
        programmes.append(dict(code=code, title=title, line=line, scores=scores))
    return programme_records(programmes, source, ('budget', 'special', 'target'))


def programme_records(programmes, source, labels):
    year = source['year']
    records = []
    keys = set()
    for programme in programmes:
        title = ' '.join(programme['title'].split())
        key = (programme['code'], title)
        if key in keys:
            raise ValueError(f'Duplicate KBSU programme in {year}, line {programme["line"]}')
        keys.add(key)
        for label, value in zip(labels, programme['scores'], strict=True):
            if not value:
                continue
            contract = label == 'contract'
            records.append(dict(university_id=UNIVERSITY, year=year, code=programme['code'], title=title,
                                study_form='full-time', funding='contract' if contract else 'budget',
                                quota=None if label in {'budget', 'contract', 'special_2022'} else label,
                                published_column=label, cutoff_score=int(value), source_url=source['url'],
                                source_sha256=source['sha256'], source_line=programme['line']))
    if not records:
        raise ValueError(f'No KBSU cutoffs for {year}')
    return records, len(programmes)


def build(root):
    sources = json.loads((root / 'sources.json').read_text(encoding='utf-8'))
    records = []
    coverage = []
    for source in sources:
        path = root / 'originals' / f'{source["sha256"]}.pdf'
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != source['sha256']:
            raise ValueError(f'Original SHA-256 mismatch for {source["year"]}')
        if source['year'] == 2021:
            year_rows, programmes = parse_grid_2021(raw, source)
        else:
            layout = subprocess.run(['pdftotext', '-layout', '-nopgbrk', '-', '-'], input=raw,
                                    capture_output=True, check=True).stdout.decode('utf-8')
            year_rows, programmes = parse_layout(layout, source)
        records.extend(year_rows)
        coverage.append(dict(year=source['year'], programmeRows=programmes,
                             programmesWithCutoffs=len({(r['code'], r['title']) for r in year_rows}),
                             labels=len(year_rows), byColumn=dict(sorted(Counter(
                                 r['published_column'] for r in year_rows).items()))))
    csv_text = io.StringIO(newline='')
    writer = csv.DictWriter(csv_text, fieldnames=FIELDS, lineterminator='\n')
    writer.writeheader()
    writer.writerows(records)
    dataset = csv_text.getvalue().encode('utf-8')
    passport = dict(universityId=UNIVERSITY, universities=1, sources=sources,
                    datasetSha256=sha256(dataset).hexdigest(), coverage=coverage,
                    trainingEligibleRows=0,
                    limitations=['One university; only the full-time scope of the pinned tables.',
                                 'The budget column does not name a quota. The 2022 «Спец. квота» abbreviation is retained as a distinct source column.',
                                 'The 2021 pediatrics target cell contains two scores without disambiguating labels and is excluded.',
                                 'Official competition-group IDs, places and historical rules are absent.',
                                 'No verified first-publication time for point-in-time training joins.'])
    return {'cutoffs.csv': dataset,
            'passport.json': (json.dumps(passport, ensure_ascii=False, indent=2) + '\n').encode('utf-8')}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Verify generated artifacts byte-for-byte')
    args = parser.parse_args()
    for name, body in build(ROOT).items():
        path = ROOT / name
        if args.check:
            if path.read_bytes() != body:
                parser.exit(1, f'{path} differs from the original documents\n')
        else:
            path.write_bytes(body)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
