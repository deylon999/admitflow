"""Aggregate the official ASU 2023 budget enrollment orders without publishing applicant codes."""
import argparse
import io
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/adyg-enrollment'
BASE_URL = 'https://adygnet.ru/applicants/priemnaya-kampaniya-2023/spiski-zachisl/doc/'
GRID_DIGEST = '55326bffdce19e3e0b2b01017342f63647e4cc08cc4ed4a6ec484e55d4f9e2a6'
SOURCES = {
    GRID_DIGEST: ('1%201737.pdf', '1737', '2023-08-14', 'full-time', 'Очно', 3, 4),
    'bd792d4ea7f35c2e2ab829b527e058d71a021aeff645f0a88ae99aaa25712224': (
        '1%201725.pdf', '1725', '2023-08-09', 'full-time', 'Очно', 30, 472,
    ),
    '7db84e6ffe88e69f1303b2e2f478db719940b045d7c092d20744c879f5a9ab54': (
        '2%201727.pdf', '1727', '2023-08-09', 'extramural', 'Заочно', 5, 53,
    ),
    '760af25fc5bc3409533a3bf2c4ca2eafccf5a070a498a46653d24d991b5aba27': (
        '2%201738.pdf', '1738', '2023-08-14', 'extramural', 'Заочно', 1, 2,
    ),
}



def extract_grid(raw, group_pattern, order_marker):
    import pdfplumber

    with pdfplumber.open(io.BytesIO(raw)) as pdf:
        page, = pdf.pages
        tables = page.find_tables()
        if len(tables) != 3:
            raise ValueError('Unexpected order table count')
        end = 0
        records = []
        total_rows = 0
        for i, table in enumerate(tables, start=1):
            text = page.crop((0, end, page.width, table.bbox[1])).extract_text()
            titles = re.findall(r'^Конкурсная группа - (.+)$', text, flags=re.MULTILINE)
            title, = titles
            end = table.bbox[3]
            programme = group_pattern.fullmatch(title)
            if ('Уровень подготовки - Бакалавриат' not in text
                    or 'Основание поступления - Бюджетная основа' not in text):
                raise ValueError(f'Unexpected enrollment scope in table {i}')
            header, *rows = table.extract()
            if ' '.join(header[2].split()) != 'Сумма баллов' or ' '.join(header[3].split()) != 'Сумма баллов по предметам':
                raise ValueError(f'Unexpected score headers in table {i}')
            scores = []
            for n, row in enumerate(rows, start=1):
                if (len(row) != 9 or row[0] != str(n) or ' '.join(row[-1].split()) != order_marker
                        or not all((row[j] or '').isdecimal() for j in (2, 3, 7))):
                    raise ValueError(f'Unexpected score row in table {i}')
                score, exams, achievements = (int(row[j]) for j in (2, 3, 7))
                if score <= 0 or score != exams + achievements:
                    raise ValueError(f'Invalid published score in table {i}')
                scores.append(score)
            total_rows += len(scores)
            if not programme:
                if i != 1 or not title.endswith('Технология-искусственного-'):
                    raise ValueError(f'Unexpected truncated group in table {i}')
                continue
            records.append(dict(programmeCode=programme[1], competitionGroup=title, competitionGroupId=None,
                                sourceGroup=i, seats=None, enrolledByOrder=len(scores),
                                minimumEnrolledScore=min(scores)))
    if total_rows != 4 or len(records) != 2:
        raise ValueError('Unexpected order totals')
    return records, 1


def extract(raw):
    digest = sha256(raw).hexdigest()
    if digest not in SOURCES:
        raise ValueError('Original SHA-256 mismatch')
    filename, order, date, form, published_form, groups, enrollment_rows = SOURCES[digest]
    year, month, day = date.split('-')
    order_marker = f'№ {order} от {day}.{month}.{year}'
    group_pattern = re.compile(r'(\d{2}\.0[35]\.\d{2})_.+_' + published_form + '_Бюджет')
    if digest == GRID_DIGEST:
        records, skipped = extract_grid(raw, group_pattern, order_marker)
    else:
        records, skipped = extract_layout(raw, group_pattern, order_marker, order, groups, enrollment_rows)
    return dict(universityId='miccedu-1', year=2023, studyForm=form, funding='budget',
                orderNumber=order, orderDate=date, source=dict(url=BASE_URL + filename, sha256=digest),
                records=records, coverage=dict(groups=len(records), enrolled=sum(r['enrolledByOrder'] for r in records),
                                               groupsWithTruncatedNames=skipped),
                trainingEligibleRows=0,
                limitations=['The minimum applies to this dated order only. Later orders can change the final results.',
                             'The table does not give stable group IDs or seat counts.',
                             'The original contains applicant codes and is held outside Git.'])


def extract_layout(raw, group_pattern, order_marker, order, groups, enrollment_rows):
    layout = subprocess.check_output(['pdftotext', '-layout', '-nopgbrk', '-', '-'], input=raw).decode('utf-8')
    sections = re.split(r'^Конкурсная группа - ', layout, flags=re.MULTILINE)[1:]
    if len(sections) != groups or layout.count(order_marker) != enrollment_rows:
        raise ValueError('Unexpected group or order count')
    records = []
    skipped = 0
    for i, section in enumerate(sections, start=1):
        title, *lines = section.splitlines()
        title = title.strip()
        programme = group_pattern.fullmatch(title)
        if not programme:
            if order != '1725' or title != '44.03.05_Педагогическое-образование_Безопасность-жизнедеятельности-и-Физическая-':
                raise ValueError(f'Unexpected group title: {i}')
            skipped += 1
            continue
        level = 'Бакалавриат' if programme[1].split('.')[1] == '03' else 'Специалитет'
        if (f'Уровень подготовки - {level}' not in section
                or 'Основание поступления - Бюджетная основа' not in section
                or 'Сумма баллов' not in section):
            raise ValueError(f'Unexpected scope or score headers: {i}')
        scores = []
        applicant_codes = set()
        for line in lines:
            if order_marker not in line:
                continue
            cells = re.split(r'\s{2,}', line.strip())
            if (len(cells) not in (9, 10) or not cells[0].isdecimal() or cells[1] in applicant_codes
                    or cells[-1] != order_marker or not all(c.isdecimal() for c in cells[2:-1])):
                raise ValueError(f'Unexpected score row: group {i}')
            total, exams, *_, achievements = map(int, cells[2:-1])
            if total != exams + achievements or total <= 0:
                raise ValueError(f'Invalid published score: group {i}')
            applicant_codes.add(cells[1])
            scores.append(total)
        if not scores:
            raise ValueError(f'No enrollment rows: group {i}')
        records.append(dict(programmeCode=programme[1], competitionGroup=title, competitionGroupId=None,
                            sourceGroup=i, seats=None, enrolledByOrder=len(scores),
                            minimumEnrolledScore=min(scores)))
    return records, skipped


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = extract(args.original.read_bytes())
    output = ROOT / f"order-{data['orderNumber']}-2023.json"
    body = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if output.read_bytes() != body:
            parser.exit(1, 'Published order aggregate is out of date\n')
    else:
        output.write_bytes(body)


if __name__ == '__main__':
    main()
