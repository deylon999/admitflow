"""Aggregate the official ASU enrollment orders without retaining applicant identifiers."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re


from bs4 import BeautifulSoup


ROOT = Path(__file__).resolve().parents[2] / 'ml/data/adyg-enrollment'
DIGEST = '5470bb314efa11ac761b2279942f78690769b76e30a1cc3974138ecc32c8d600'
URL = ('https://adygnet.ru/applicants/priemnaya-kampaniya-2024/'
       'spiski-zachislennih-2024/09.08.2024/ochno.htm')
ORDER = '№ 1875 от 09.08.2024'
HEADER = ['№', 'Уникальный код', 'Сумма баллов', 'Сумма баллов по предметам',
          'Сумма баллов за инд.дост.(конкурсные)', 'Представление приказа', '', '']
ADDITIONAL_DIGEST = '7d167095b7b7584c1f1b6309d7edc551d1b3fa67284623993f9095da31e921a5'
ADDITIONAL_URL = ('https://adygnet.ru/applicants/priemnaya-kampaniya-2024/spiski-zachislennih-2024/'
                  '28.08.2024/o-zachislenii-na-1-kurs-ochnoj-formy-obuchenija--v-ramkah-kcp-po-programmam-bakalavriata.htm')
ADDITIONAL_HEADER = ['№', 'Уникальный код', 'Сумма баллов', 'Вид документа', 'Представление приказа',
                     'Без вступительных испытаний', 'Текущий оригинал из ЕПГУ',
                     'Дата подачи заявления', 'Номер заявления', '', '']
STANDARD_ORDERS = {
    DIGEST: (URL, ORDER, 'full-time', ('Очно',), 32),
    '2b5dc70470616ddc46a0883e8b788971b444016c333bc810898625b57f237cc1': (
        URL.replace('/ochno.htm', '/ochno-zaochno.htm'), '№ 1876 от 09.08.2024',
        'part-time', ('Очно-Заочно', 'Очно-Заочная'), 2,
    ),
    '034b335f0890694ff4fce2c2c7829d1cd8556c7714d60a55530573cc04a69a43': (
        URL.replace('/ochno.htm', '/zaochno.htm'), '№ 1877 от 09.08.2024',
        'extramural', ('Заочно', 'Заочная'), 9,
    ),
}
GROUP = re.compile(r'Конкурсная группа - (\d{2}\.0[35]\.\d{2})(_.+)_([^_]+)_Бюджет(_Доп)?')
COUNTS = re.compile(r'Всего мест: (\d+)\. Зачислено: (\d+)\. К зачислению: (\d+)\.')


def extract(raw):
    digest = sha256(raw).hexdigest()
    if digest in STANDARD_ORDERS:
        url, order, study_form, form_labels, expected_groups = STANDARD_ORDERS[digest]
        date = '2024-08-09'
        header, header_index, count_index, order_index = HEADER, 9, 7, 5
        additional = False
    elif digest == ADDITIONAL_DIGEST:
        url, order, date = ADDITIONAL_URL, '№ 1967 от 28.08.2024', '2024-08-28'
        header, header_index, count_index, order_index = ADDITIONAL_HEADER, 8, 6, 4
        additional, expected_groups = True, 7
        study_form, form_labels = 'full-time', ('Очно',)
    else:
        raise ValueError('Original SHA-256 mismatch')
    document = BeautifulSoup(raw, 'html.parser')
    records = []
    groups = set()
    for i, table in enumerate(document.select('table'), start=1):
        rows = [[' '.join(cell.stripped_strings) for cell in row.find_all('td', recursive=False)]
                for row in table.select('tr')]
        if (len(rows) <= header_index + 1 or any(len(row) != 3 for row in rows[:header_index])
                or rows[header_index] != header):
            raise ValueError(f'Unexpected table structure: {i}')
        candidates = rows[header_index + 1:]
        title = GROUP.fullmatch(rows[4][0])
        counts = COUNTS.fullmatch(rows[count_index][0])
        if (not title or bool(title[4]) != additional or title[3] not in form_labels or not counts
                or rows[5][0] != 'Основание поступления - Бюджетная основа'
                or (not additional and rows[2][0] != 'Дата формирования - 09.08.2024. Время формирования - 12:47:00.')):
            raise ValueError(f'Unexpected group metadata: {i}')
        published_name = title[0].removeprefix('Конкурсная группа - ')
        if published_name in groups:
            raise ValueError(f'Duplicate competition group: {i}')
        groups.add(published_name)
        seats, enrolled, remaining = map(int, counts.groups())
        if enrolled != len(candidates) or seats != enrolled + remaining:
            raise ValueError(f'Inconsistent seat or enrollment counts: {i}')
        scores = []
        for position, row in enumerate(candidates, start=1):
            if (len(row) != len(header) or row[0] != str(position) or row[order_index] != order
                    or not re.fullmatch(r'[1-9][0-9]{1,2}', row[2])):
                raise ValueError(f'Unexpected order row: table {i}, row {position}')
            scores.append(int(row[2]))
        records.append(dict(programmeCode=title[1], competitionGroup=published_name, competitionGroupId=None,
                            sourceTable=i, seats=seats, enrolledByOrder=enrolled, seatsRemaining=remaining,
                            minimumEnrolledScore=min(scores)))

    if len(records) != expected_groups:
        raise ValueError('Unexpected group count')
    return dict(universityId='miccedu-1', year=2024, studyForm=study_form, funding='budget',
                orderNumber=order.split()[1], orderDate=date,
                source=dict(url=url, sha256=digest), records=records,
                coverage=dict(groups=len(records), enrolled=sum(row['enrolledByOrder'] for row in records)),
                trainingEligibleRows=0,
                limitations=['The minimum applies to this dated order only. Later orders can change the final results.',
                             'The source publishes competition group names and omits stable group IDs.',
                             'The exact original is held outside Git because it contains applicant codes.'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('original', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    data = extract(args.original.read_bytes())
    output = ROOT / f"order-{data['orderNumber']}-2024.json"
    body = (json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode()
    if args.check:
        if output.read_bytes() != body:
            parser.exit(1, 'Published order aggregate is out of date\n')
    else:
        output.write_bytes(body)


if __name__ == '__main__':
    main()
