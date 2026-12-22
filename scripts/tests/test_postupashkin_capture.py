import unittest

from scripts.data.capture_postupashkin import parse_index, parse_list, parse_university

META = {'url': 'https://www.postupashkin.ru/priem-2026/prikazy',
        'fetchedAt': '2026-12-22T18:00:00+00:00', 'sha256': 'a' * 64}


class PostupashkinCaptureTest(unittest.TestCase):
    def test_index_row_and_official_links(self):
        body = b'''<html><head><meta name="description" content="desc"></head><body>
        <table><tbody id="prBody">
        <tr data-q="Example University" data-f="yes off" data-bp="3193" data-mp="2354"
            data-qp="781" data-pp="7783" data-bvi="80" data-enr="8803">
          <td><a class="vz" href="/catalog/example/priem-2026/prikazy">Example</a></td>
          <td class="ct">Moscow</td><td>3193</td><td>2354</td><td>781</td><td>7783</td><td>80</td>
          <td>8803 <a href="https://example.edu/orders" title="official">order</a></td>
        </tr></tbody></table></body></html>'''
        parsed = parse_index(body, META)
        self.assertEqual(parsed['universitiesCount'], 1)
        row = parsed['universities'][0]
        self.assertEqual(row['slug'], 'example')
        self.assertEqual(row['city'], 'Moscow')
        self.assertEqual(row['statusFlags'], ['yes', 'off'])
        self.assertEqual((row['budgetPlaces'], row['mainPlaces'], row['quotaPlaces'],
                          row['paidPlaces'], row['bvi'], row['enrolled']),
                         (3193, 2354, 781, 7783, 80, 8803))
        self.assertEqual(row['officialLinks'][0]['url'], 'https://example.edu/orders')

    def test_university_groups_and_list_rows(self):
        html = '''<html><head><title>Example</title></head><body>
        <h2>Основной этап — общий конкурс</h2>
        <table><tr><th>Направление</th><th>Уровень · форма</th><th>Мест</th><th>Заявл.</th>
        <th>Согласий</th><th>в т.ч. БВИ</th><th>✅ Зачислено</th><th>Проходной по приказу</th></tr>
        <tr><td><a href="/catalog/example/priem-2026/list/42">01.03.02 Информатика</a></td>
        <td>Бакалавриат · Очная</td><td>19</td><td>3 930</td><td>1 014</td><td>7</td>
        <td>✅ 19 → список 🏛 приказ вуза: 19</td><td>284</td></tr></table></body></html>'''
        parsed = parse_university(html.encode('utf-8'), {**META, 'url': 'https://www.postupashkin.ru/catalog/example/priem-2026/prikazy'}, 'example')
        self.assertEqual(parsed['groupsCount'], 1)
        group = parsed['groups'][0]
        self.assertEqual(group['listGid'], 42)
        self.assertEqual(group['places'], 19)
        self.assertEqual(group['applications'], 3930)
        self.assertEqual(group['consents'], 1014)
        self.assertEqual(group['bvi'], 7)
        self.assertEqual(group['enrolled'], 19)
        self.assertEqual(group['orderEnrolled'], 19)
        self.assertEqual(group['cutoff'], '284')

        payload = {
            'list_source': 'ratings', 'as_of': '2026-09-05 11:37:17', 'count': 1,
            'places': 4, 'enrolled': 1, 'gate_locked': False,
            'html': '''<table><tr id="app-123456" class="rcons rcut" data-review="0"
                data-consent="1" data-place="1">
                <td class="lb lnw"><span class="pnum">1</span> ✅ зачислен</td>
                <td class="lmono">123456</td><td class="lr lb">200</td><td class="lr lc2">2</td>
                <td class="lm">ВПП</td><td class="lm">1</td><td class="lm lcons">✓ЕПГУ</td>
                </tr></table>'''
        }
        result = parse_list(payload, META, {'listGid': 42})
        self.assertEqual(result['rowCount'], 1)
        row = result['rows'][0]
        self.assertEqual(row['publicId'], '123456')
        self.assertEqual(row['officialRank'], 1)
        self.assertEqual(row['score'], 200)
        self.assertEqual(row['priority'], 1)
        self.assertTrue(row['enrolled'])
        self.assertEqual(row['consent'], '1')

    def test_nested_exam_labels_do_not_corrupt_score(self):
        payload = {
            'list_source': 'ratings', 'gate_locked': False,
            'html': '''<table><tr id="app-777" data-consent="1">
                <td>1 🟢</td><td>777</td>
                <td>301<div>ДВИ 1: 100</div><div>ДВИ 2: 100</div></td>
                <td>10</td><td></td><td>2</td><td>✓ЕПГУ</td>
                </tr></table>''',
        }
        result = parse_list(payload, META, {'listGid': 42})
        self.assertEqual(result['rows'][0]['score'], 301)


if __name__ == '__main__':
    unittest.main()
