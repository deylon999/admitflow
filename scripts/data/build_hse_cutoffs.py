"""Reproduce the published Moscow HSE historical cutoff evidence."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/hse-cutoffs'
SOURCES = {
    2019: '521d32f099d4367bdd5b3a0c34b9e72ee4fa177e714fe01d02fa91361004ce34',
    2020: 'd4bd6fd41013c3ac784a797b81549b3cc2fea7270989c9b3e30edb2d2bc1bdd8',
    2021: '7eaed946eb55f1578998c11afc1587e85c15dbd193e6a61eee7c7090f8cdf9fe',
    2022: 'ef496eb49b81e124e996847f7b51894586316feaa4a7e18ecb61250bb8588ae6',
    2023: '20f789f53110460e67b6a5234794fd2b28df063ccc4eca19d4192c8363980025',
    2024: '267815fb11211bd6e7d9dde9598861c51750e10fbf1a92316d45b27cd4bb05b6',
    2025: 'bf26868a87889e0eb021d9b2434f814e9b6ef23c7818081a88c31b4eebabdb69',
}
TITLE = 'Направление подготовки (специальность) / образовательная программа'
PROGRAMME = re.compile(r'(?:Направление подготовки |Специальность )?(\d{2}\.0[35]\.\d{2}) .+', re.I)
SECTION = re.compile(r'\d{2}\.00\.00 .+')


def label(cell):
    return ' '.join(cell.get_text(' ', strip=True).split())


def cutoff(value):
    if value in {'', '-', '–', '—', '-*', '– *'}:
        return None
    if not re.fullmatch(r'[1-9][0-9]{0,2}', value):
        raise ValueError(f'Unexpected cutoff: {value!r}')
    return int(value)


def extract(year, body):
    if sha256(body).hexdigest() != SOURCES[year]:
        raise ValueError('Original SHA-256 mismatch')
    document = BeautifulSoup(body, 'html.parser')
    heading = (f'Проходные баллы на бюджетные места – {year}' if year < 2025 else
               'Проходные баллы на бюджетные и платные места – 2025')
    if year <= 2021:
        heading = heading.replace('–', '-')
    if [label(node) for node in document.select('h1')] != [heading]:
        raise ValueError('Unexpected campaign heading')
    headers = ([TITLE, f'Проходной балл-{year}'] if year < 2025 else
               [TITLE, 'Проходной балл на бюджетные места', 'Проходной балл на платные места'])
    if year <= 2021:
        headers = [TITLE, 'Проходной балл']
    shared_cell = {2019: (40, 2), 2020: (43, 2), 2021: (43, 2), 2022: (44, 3), 2023: (44, 3)}.get(year)
    tables = [table for table in document.select('table')
              if [label(cell) for cell in table.select_one('tr').find_all(['td', 'th'], recursive=False)] == headers]
    table, = tables
    code = None
    records = []
    used = set()
    shared_rows = 0
    for line, row in enumerate(table.select('tr')[1:], start=2):
        cells = row.find_all(['td', 'th'], recursive=False)
        title, *values = map(label, cells)
        programme = PROGRAMME.fullmatch(title)
        section = SECTION.fullmatch(title)
        if programme or section:
            if any(values) or (len(cells) not in (1, len(headers))):
                raise ValueError(f'Unexpected section layout, row {line}')
            code = programme[1] if programme else None
            continue
        if (shared_cell and line == shared_cell[0] and code == '38.03.01' and len(cells) == 2
                and cells[1].get('rowspan') == str(shared_cell[1])):
            shared_rows = shared_cell[1] - 1
            continue
        if shared_rows:
            if len(cells) != 1 or not title:
                raise ValueError(f'Unexpected shared cutoff, row {line}')
            shared_rows -= 1
            continue
        if not code or not title or len(cells) != len(headers) or (code, title) in used:
            raise ValueError(f'Ambiguous programme, row {line}')
        used.add((code, title))
        records.append(dict(programmeCode=code, programme=title,
                            level='bachelor' if code.split('.')[1] == '03' else 'specialist',
                            studyForm=None, competitionGroupId=None, quota=None, seats=None, sourceRow=line,
                            budgetCutoff=cutoff(values[0]), contractCutoff=cutoff(values[1]) if year == 2025 else None))
    return records


def build():
    campaigns = []
    for year, digest in SOURCES.items():
        records = extract(year, (ROOT / f'{digest}.html').read_bytes())
        campaigns.append(dict(year=year, source=dict(url=f'https://ba.hse.ru/result{year}', sha256=digest),
                              coverage=dict(programmes=len(records),
                                            budgetScores=sum(row['budgetCutoff'] is not None for row in records),
                                            contractScores=sum(row['contractCutoff'] is not None for row in records)),
                              records=records))
    dataset = dict(universityId='miccedu-1766', campaigns=campaigns, trainingEligibleRows=0,
                   limitations=['The pages publish programme cutoffs without stable competition group IDs, '
                                'quota, study form, seat counts or point-in-time publication dates.',
                                'The 2019–2024 pages publish budget cutoffs only.',
                                'Economy programme rows sharing one score cell in the 2019–2023 sources are excluded.'])
    return (json.dumps(dataset, ensure_ascii=False, indent=2) + '\n').encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    output = ROOT / 'cutoffs.json'
    if args.check:
        if build() != output.read_bytes():
            parser.exit(1, 'Published artefact differs from the original\n')
    else:
        output.write_bytes(build())


if __name__ == '__main__':
    main()
