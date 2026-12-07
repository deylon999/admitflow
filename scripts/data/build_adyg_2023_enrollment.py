"""Aggregate the official ASU 2023 budget enrollment orders without publishing applicant codes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/adyg-enrollment'
BASE_URL = 'https://adygnet.ru/applicants/priemnaya-kampaniya-2023/spiski-zachisl/doc/'
SOURCES = {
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



def extract(raw):
    digest = sha256(raw).hexdigest()
    if digest not in SOURCES:
        raise ValueError('Original SHA-256 mismatch')
    filename, order, date, form, published_form, groups, enrollment_rows = SOURCES[digest]
    year, month, day = date.split('-')
    order_marker = f'№ {order} от {day}.{month}.{year}'
    group_pattern = re.compile(r'(\d{2}\.0[35]\.\d{2})_.+_' + published_form + '_Бюджет')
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
    return dict(universityId='miccedu-1', year=2023, studyForm=form, funding='budget',
                orderNumber=order, orderDate=date, source=dict(url=BASE_URL + filename, sha256=digest),
                records=records, coverage=dict(groups=len(records), enrolled=sum(r['enrolledByOrder'] for r in records),
                                               groupsWithTruncatedNames=skipped),
                trainingEligibleRows=0,
                limitations=['The minimum applies to this dated order only. Later orders can change the final results.',
                             'The table does not give stable group IDs or seat counts.',
                             'The original contains applicant codes and is held outside Git.'])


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
