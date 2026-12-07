"""Aggregate the official ASU order 1725 without publishing applicant codes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/adyg-enrollment'
DIGEST = 'bd792d4ea7f35c2e2ab829b527e058d71a021aeff645f0a88ae99aaa25712224'
URL = 'https://adygnet.ru/applicants/priemnaya-kampaniya-2023/spiski-zachisl/doc/1%201725.pdf'
ORDER_MARKER = '№ 1725 от 09.08.2023'
GROUP = re.compile(r'(\d{2}\.0[35]\.\d{2})_.+_Очно_Бюджет')


def extract(raw):
    if sha256(raw).hexdigest() != DIGEST:
        raise ValueError('Original SHA-256 mismatch')
    layout = subprocess.check_output(['pdftotext', '-layout', '-nopgbrk', '-', '-'], input=raw).decode('utf-8')
    sections = re.split(r'^Конкурсная группа - ', layout, flags=re.MULTILINE)[1:]
    if len(sections) != 30 or layout.count(ORDER_MARKER) != 472:
        raise ValueError('Unexpected group or order count')
    records = []
    skipped = 0
    for i, section in enumerate(sections, start=1):
        title, *lines = section.splitlines()
        title = title.strip()
        programme = GROUP.fullmatch(title)
        if not programme:
            if title != '44.03.05_Педагогическое-образование_Безопасность-жизнедеятельности-и-Физическая-':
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
            if ORDER_MARKER not in line:
                continue
            cells = re.split(r'\s{2,}', line.strip())
            if (len(cells) not in (9, 10) or not cells[0].isdecimal() or cells[1] in applicant_codes
                    or cells[-1] != ORDER_MARKER or not all(c.isdecimal() for c in cells[2:-1])):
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
    return dict(universityId='miccedu-1', year=2023, studyForm='full-time', funding='budget',
                orderNumber='1725', orderDate='2023-08-09', source=dict(url=URL, sha256=DIGEST),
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
    output = ROOT / 'order-1725-2023.json'
    body = (json.dumps(extract(args.original.read_bytes()), ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if output.read_bytes() != body:
            parser.exit(1, 'Published order aggregate is out of date\n')
    else:
        output.write_bytes(body)


if __name__ == '__main__':
    main()
