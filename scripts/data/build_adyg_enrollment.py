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
QUOTA_ORDERS = {
    '6020ab758fee4c5fc2a2e75645750038c289d7bf578f2e22a6e6b3b0ea55f3f6': (
        '1851', 'celevoj_ochno.htm', 'target', 'Бюджет_Целевой', 'Целевой прием', 8,
    ),
    '11e8f44dab46d17a04e2373147d1d9f3d08a0417333893e0bc5db305addd1775': (
        '1853', 'osoboe-pravo_ochno.htm', 'special', '(?:Бюджет_)?Особое-право', 'Бюджетная основа', 20,
    ),
    '5f9518ac53089cf56691c6024d0495e5200978f6b820ccda95d087fc2b5ac65d': (
        '1857', 'otdelnaja_ochno.htm', 'separate', '(?:Бюджет_)?Спец', 'Бюджетная основа', 10,
    ),
}
AUGUST_QUOTA_ORDERS = {
    'c158576586a305afee73b935c4d28df5bf1eedaf79d666ce43d80a7e9f0c52e7': (
        '1961', 'otdelnoj', 'separate', 'Спец_Доп', 1,
    ),
    '49b4ae1396c9040780e30795f482e8c51b087ebcf6930427546eee0e8afe9ae9': (
        '1963', 'osoboj', 'special', 'Бюджет_Особое-право_Доп', 3,
    ),
}
AUGUST_QUOTA_HEADER = ['№', 'Уникальный код', 'Сумма баллов', 'Представление приказа',
                       'Без вступительных испытаний', '', '']
COUNTS = re.compile(r'Всего мест: (\d+)\. Зачислено: (\d+)\. К зачислению: (\d+)\.')


def extract(raw):
    digest = sha256(raw).hexdigest()
    august_quota = digest in AUGUST_QUOTA_ORDERS
    quota = None
    basis = 'Бюджетная основа'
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
    elif august_quota:
        number, filename_quota, quota, suffix, expected_groups = AUGUST_QUOTA_ORDERS[digest]
        url = (URL.split('/09.08.2024/')[0] + '/27.08.2024/'
               'o-zachislenii-na-1-kurs-ochnoj-formy-obuchenija-na-mesta-v-predelah-'
               f'{filename_quota}-kvoty.htm')
        order, date = f'№ {number} от 27.08.2024', '2024-08-27'
        study_form = 'full-time'
        header, header_index, count_index, order_index = AUGUST_QUOTA_HEADER, 8, 6, 3
        group_pattern = re.compile(r'Конкурсная группа - (\d{2}\.0[35]\.\d{2})_.+_Очно_' + suffix)
    elif digest in QUOTA_ORDERS:
        number, filename, quota, suffix, basis, expected_groups = QUOTA_ORDERS[digest]
        url = URL.split('/09.08.2024/')[0] + '/30.07.2024/prikaz-30.07.2024/' + filename
        order, date = f'№ {number} от 30.07.2024', '2024-07-30'
        study_form = 'full-time'
        header, header_index, order_index = HEADER, 8, 5
        group_pattern = re.compile(r'Конкурсная группа - (\d{2}\.0[35]\.\d{2})_.+_Очно_' + suffix)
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
        title = (group_pattern if quota else GROUP).fullmatch(rows[4][0])
        if not title or rows[5][0] != f'Основание поступления - {basis}':
            raise ValueError(f'Unexpected group metadata: {i}')
        if august_quota and number == '1961' and i == 2:
            if not all(len(row) == len(header) and row[3] == '№ 1960 от 27.08.2024' and row[4]
                       for row in candidates):
                raise ValueError('Unexpected separate order in the 1961 source')
            continue
        if quota and not august_quota:
            if rows[6][0]:
                raise ValueError(f'Unexpected quota count row: {i}')
            seats, enrolled, remaining = None, len(candidates), None
        else:
            counts = COUNTS.fullmatch(rows[count_index][0])
            if (not counts or (not august_quota and (
                bool(title[4]) != additional or title[3] not in form_labels
                or (not additional and rows[2][0] != 'Дата формирования - 09.08.2024. Время формирования - 12:47:00.')
            ))):
                raise ValueError(f'Unexpected group metadata: {i}')
            seats, enrolled, remaining = map(int, counts.groups())
            if enrolled != len(candidates) or seats != enrolled + remaining:
                raise ValueError(f'Inconsistent seat or enrollment counts: {i}')
        published_name = title[0].removeprefix('Конкурсная группа - ')
        if published_name in groups:
            raise ValueError(f'Duplicate competition group: {i}')
        groups.add(published_name)
        scores = []
        for position, row in enumerate(candidates, start=1):
            if (len(row) != len(header) or row[0] != str(position) or row[order_index] != order
                    or (august_quota and row[4]) or not re.fullmatch(r'[1-9][0-9]{1,2}', row[2])):
                raise ValueError(f'Unexpected order row: table {i}, row {position}')
            scores.append(int(row[2]))
        records.append(dict(programmeCode=title[1], competitionGroup=published_name, competitionGroupId=None,
                            sourceTable=i, seats=seats, enrolledByOrder=enrolled, seatsRemaining=remaining,
                            minimumEnrolledScore=min(scores)))

    if len(records) != expected_groups:
        raise ValueError('Unexpected group count')
    return dict(**({'quota': quota} if quota else {}), universityId='miccedu-1', year=2024, studyForm=study_form, funding='budget',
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
