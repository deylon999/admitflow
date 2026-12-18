"""Synthetic documents exercise extraction; real-original evidence lives in reviews."""
from copy import deepcopy
import hashlib
import json
from types import SimpleNamespace

import pytest
from bs4 import BeautifulSoup

from app.program_catalog_review import EXTRACTORS, bmstu_major_2026, extract_reviewed, load_reviews

HSE = '''<div id="w-3369"><p class="lead">В 2027 году: бакалаврские программы
<a href="http://design.hse.ru/ba/program/fashion">«Example Fashion»</a>,
<a href="http://design.hse.ru/ba/program/art">«Example Art»</a>
(Школа дизайна НИУ ВШЭ — Москва),
<a href="http://design.hse.ru/ba/program/branch">«Example Fashion»</a> Санкт-Петербург.</p></div>
<p>В 2026 году 100 мест, бюджет, ЕГЭ: эти сведения не относятся к2027.</p>'''
SGU = '''<li class="burger-menu__wrap-sub-disclosure"><a class="burger-menu__sub-disclosure">Приём 2026</a>
<a href="https://www.sgu.ru/node/240763">Source plan</a></li>
<h2>Количество мест по очной форме обучения</h2><div class="subtitle">СГУ (головной вуз) Бакалавриат</div>
<table><tr><th>Faculty</th><th>Programme</th><th>Бюджет (общее число мест)</th><th>15.04.2026</th><th>Special</th><th>Отдельная квота</th><th>платных</th><th></th></tr>
<tr><td>Faculty A</td><td class="direction-name">06.03.01 Example Biology</td><td>50</td><td></td><td>5</td><td>5</td><td>15</td><td></td></tr>
<tr><td>Faculty B</td><td><div class="direction-name">05.03.02 Example Geography</div></td><td>15</td><td></td><td>2</td><td>2</td><td>15</td><td></td></tr></table>'''


def package(source):
    hse = source == 'hse'
    text = HSE if hse else SGU
    review = dict(university_id='miccedu-1766' if hse else 'sgu-saratov', year=2027 if hse else 2026,
        level='bachelor', url='https://design.hse.ru/ba/join' if hse else 'https://www.sgu.ru/node/240763',
        original_sha256=hashlib.sha256(text.encode()).hexdigest(),
        extractor_version='hse-moscow-announcement-v1' if hse else 'sgu-head-full-time-plan-v1',
        selection=[dict(source_key=k) for k in (['/ba/program/fashion', '/ba/program/art'] if hse else ['06.03.01', '05.03.02'])])
    review['programs'] = EXTRACTORS[review['extractor_version']](BeautifulSoup(text, 'html.parser'), review)
    return text.encode(), review


def test_target_announcement_does_not_import_historical_conditions():
    body, review = package('hse')
    result = extract_reviewed(body, review)
    assert [p['title'] for p in result] == ['Example Fashion', 'Example Art']
    assert all(p['code'] is p['study_form'] is p['funding'] is p['category'] is p['seats'] is None for p in result)
    assert all(p['groups'] == [] and p['admission_totals'] is None for p in result)


def test_totals_quotas_and_blank_targets_are_not_general_competition_seats():
    body, review = package('sgu')
    result = extract_reviewed(body, review)
    assert [p['code'] for p in result] == ['06.03.01', '05.03.02']
    assert result[0]['admission_totals'] == dict(budget_total=50, target_quota=None, special_quota=5, separate_quota=5, paid_total=15)
    assert all(p['seats'] is None and p['funding'] is None and p['category'] is None and p['groups'] == [] for p in result)
    assert all(p['study_form'] == 'full-time' for p in result)


@pytest.mark.parametrize('source', ['hse', 'sgu'])
def test_hash_and_reviewed_facts_cannot_be_changed_silently(source):
    body, review = package(source)
    with pytest.raises(ValueError, match='original_hash_mismatch'):
        extract_reviewed(body + b' ', review)
    changed = deepcopy(review)
    changed['programs'][0]['seats'] = 0
    with pytest.raises(ValueError, match='review_facts_mismatch'):
        extract_reviewed(body, changed)
    changed = deepcopy(review)
    changed['year'] += 1
    with pytest.raises(ValueError, match='campaign_mismatch'):
        extract_reviewed(body, changed)


def test_same_title_from_a_branch_is_not_a_moscow_programme():
    body, review = package('hse')
    review['selection'][0]['source_key'] = '/ba/program/branch'
    with pytest.raises(ValueError, match='university_scope_mismatch'):
        extract_reviewed(body, review)


@pytest.mark.parametrize('before,after', [
    ('СГУ (головной вуз)', 'СГУ (филиал)'), ('по очной форме', 'по заочной форме'),
    ('(общее число мест)', '(неизвестная колонка)'), ('<td>50</td>', '<td>unknown</td>'),
])
def test_new_structures_are_rejected_even_after_a_new_checksum_is_declared(before, after):
    body, review = package('sgu')
    changed = body.decode().replace(before, after).encode()
    review['original_sha256'] = hashlib.sha256(changed).hexdigest()
    with pytest.raises(ValueError):
        extract_reviewed(changed, review)


def test_review_package_keeps_actual_target_and_archive_years_separate():
    reviews = load_reviews()
    assert {r['key']: (r['university_id'], r['year']) for r in reviews} == {
        'asu-bachelor-extramural-2026': ('miccedu-4', 2026),
        'asu-bachelor-full-time-2026': ('miccedu-4', 2026),
        'asu-bachelor-part-time-2026': ('miccedu-4', 2026),
        'asu-specialist-extramural-2026': ('miccedu-4', 2026),
        'asu-specialist-full-time-2026': ('miccedu-4', 2026),
        'bmstu-01-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-01-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-01-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-02-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-09-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-09-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-09-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-09-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-10-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-10-05-03-specialist-2026': ('miccedu-147', 2026),
        'bmstu-10-05-05-specialist-2026': ('miccedu-147', 2026),
        'bmstu-11-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-11-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-11-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-12-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-12-03-05-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-12-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-13-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-13-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-14-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-15-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-15-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-15-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-15-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-15-03-06-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-15-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-15-05-02-specialist-2026': ('miccedu-147', 2026),
        'bmstu-16-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-16-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-16-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-16-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-17-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-17-05-02-specialist-2026': ('miccedu-147', 2026),
        'bmstu-20-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-22-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-23-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-23-05-02-specialist-2026': ('miccedu-147', 2026),
        'bmstu-24-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-24-05-01-specialist-2026': ('miccedu-147', 2026),
        'bmstu-24-05-02-specialist-2026': ('miccedu-147', 2026),
        'bmstu-24-05-04-specialist-2026': ('miccedu-147', 2026),
        'bmstu-24-05-06-specialist-2026': ('miccedu-147', 2026),
        'bmstu-27-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-27-03-04-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-27-03-05-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-28-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-38-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-38-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-38-03-05-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-45-03-02-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-45-03-03-bachelor-2026': ('miccedu-147', 2026),
        'bmstu-54-03-01-bachelor-2026': ('miccedu-147', 2026),
        'bsu-bachelor-kcp-2026': ('miccedu-17', 2026),
        'bsu-specialist-kcp-2026': ('miccedu-17', 2026),
        'miit-bachelor-places-2026': ('miccedu-1566', 2026),
        'miit-specialist-places-2026': ('miccedu-1566', 2026),
        'madi-bachelor-places-2026': ('miccedu-132', 2026),
        'madi-specialist-places-2026': ('miccedu-132', 2026),
        'mirea-fulltime-bachelor-2026': ('miccedu-134', 2026),
        'mirea-fulltime-specialist-2026': ('miccedu-134', 2026),
        'mosconsv-specialist-places-2026': ('miccedu-1647', 2026),
        'mirea-parttime-bachelor-2026': ('miccedu-134', 2026),
        'hse-design-2027': ('miccedu-1766', 2027), 'sgu-seats-2026': ('sgu-saratov', 2026),
        'hse-urban-planning-2027': ('miccedu-1766', 2027), 'nntu-metallurgy-2027': ('miccedu-169', 2027),
        'hse-bachelor-seats-2026': ('miccedu-1766', 2026),
        'hse-specialist-seats-2026': ('miccedu-1766', 2026),
        'itmo-ai-2026': ('miccedu-234', 2026), 'itmo-aiengineer-2026': ('miccedu-234', 2026),
        'itmo-bioengineering-2026': ('miccedu-234', 2026), 'itmo-chemengineering-2026': ('miccedu-234', 2026),
        'itmo-cloud-2026': ('miccedu-234', 2026), 'itmo-computer-systems-2026': ('miccedu-234', 2026),
        'itmo-design-2026': ('miccedu-234', 2026), 'itmo-devops-2026': ('miccedu-234', 2026),
        'itmo-ecotechnology-2026': ('miccedu-234', 2026), 'itmo-gamedev-2026': ('miccedu-234', 2026),
        'itmo-infochemistry-2026': ('miccedu-234', 2026), 'itmo-information-security-2026': ('miccedu-234', 2026),
        'itmo-laser-2026': ('miccedu-234', 2026), 'itmo-neurotechnologies-2026': ('miccedu-234', 2026),
        'itmo-programming-2026': ('miccedu-234', 2026), 'itmo-robotics-ai-2026': ('miccedu-234', 2026),
        'itmo-software-engineering-2026': ('miccedu-234', 2026),
        'itmo-theoretical-physics-2026': ('miccedu-234', 2026), 'itmo-urbanistics-2026': ('miccedu-234', 2026),
        'itmo-wireless-2026': ('miccedu-234', 2026),
        'ncfu-bachelor-full-time-budget-2026': ('miccedu-266', 2026),
        'nntu-bachelor-places-2026': ('miccedu-169', 2026),
        'nntu-specialist-places-2026': ('miccedu-169', 2026),
        'nstu-bachelor-extramural-plan-2026': ('miccedu-177', 2026),
        'nstu-bachelor-full-time-plan-2026': ('miccedu-177', 2026),
        'nstu-bachelor-part-time-plan-2026': ('miccedu-177', 2026),
        'nstu-specialist-full-time-plan-2026': ('miccedu-177', 2026),
        'nstu-specialist-part-time-plan-2026': ('miccedu-177', 2026),
        'nsu-bachelor-places-2026': ('miccedu-174', 2026),
        'nsu-specialist-places-2026': ('miccedu-174', 2026),
        'petrsu-bachelor-extramural-kcp-2026': ('miccedu-199', 2026),
        'petrsu-bachelor-full-time-kcp-2026': ('miccedu-199', 2026),
        'petrsu-bachelor-part-time-kcp-2026': ('miccedu-199', 2026),
        'petrsu-specialist-extramural-kcp-2026': ('miccedu-199', 2026),
        'petrsu-specialist-full-time-kcp-2026': ('miccedu-199', 2026),
        'ispu-bachelor-extramural-places-2026': ('miccedu-78', 2026),
        'ispu-bachelor-full-time-places-2026': ('miccedu-78', 2026),
        'ispu-specialist-full-time-places-2026': ('miccedu-78', 2026),
        'isu-bachelor-places-2026': ('miccedu-83', 2026),
        'isu-specialist-places-2026': ('miccedu-83', 2026),
        'isuct-bachelor-full-time-plan-2026': ('miccedu-77', 2026),
        'ivgu-bachelor-full-time-kcp-2026': ('miccedu-76', 2026),
        'ivgu-bachelor-part-time-kcp-2026': ('miccedu-76', 2026),
        'ivgu-specialist-full-time-kcp-2026': ('miccedu-76', 2026),
        'mari-bachelor-places-2026': ('miccedu-124', 2026),
        'mari-specialist-places-2026': ('miccedu-124', 2026),
        'marhi-bachelor-plan-2026': ('miccedu-133', 2026),
        'guap-bachelor-places-2026': ('guap-spb', 2026),
        'guap-specialist-places-2026': ('guap-spb', 2026),
        'guu-bachelor-places-2026': ('miccedu-60', 2026),
        'gikit-bachelor-places-2026': ('miccedu-1738', 2026),
        'gikit-specialist-places-2026': ('miccedu-1738', 2026),
        'gitis-bachelor-places-2026': ('miccedu-1717', 2026),
        'gitis-specialist-places-2026': ('miccedu-1717', 2026),
        'gstou-bachelor-places-2026': ('miccedu-61', 2026),
        'gstou-specialist-places-2026': ('miccedu-61', 2026),
        'kalmgu-bachelor-extramural-plan-2026': ('miccedu-92', 2026),
        'kalmgu-bachelor-full-time-plan-2026': ('miccedu-92', 2026),
        'kalmgu-specialist-extramural-plan-2026': ('miccedu-92', 2026),
        'kalmgu-specialist-full-time-plan-2026': ('miccedu-92', 2026),
        'kemsu-bachelor-places-2026': ('miccedu-99', 2026),
        'kemsu-specialist-places-2026': ('miccedu-99', 2026),
        'kgasu-bachelor-extramural-kcp-2026': ('miccedu-86', 2026),
        'kgasu-bachelor-full-time-kcp-2026': ('miccedu-86', 2026),
        'kgasu-bachelor-part-time-kcp-2026': ('miccedu-86', 2026),
        'kgasu-specialist-full-time-kcp-2026': ('miccedu-86', 2026),
        'kgsu-bachelor-extramural-plan-2026': ('miccedu-112', 2026),
        'kgsu-bachelor-full-time-plan-2026': ('miccedu-112', 2026),
        'kgsu-bachelor-part-time-plan-2026': ('miccedu-112', 2026),
        'kgsu-specialist-extramural-plan-2026': ('miccedu-112', 2026),
        'kgsu-specialist-full-time-plan-2026': ('miccedu-112', 2026),
        'magtu-bachelor-places-2026': ('miccedu-120', 2026),
        'magtu-specialist-places-2026': ('miccedu-120', 2026),
        'muctr-bachelor-places-2026': ('miccedu-223', 2026),
        'muctr-specialist-places-2026': ('miccedu-223', 2026),
        'mephi-bachelor-places-2026': ('miccedu-165', 2026),
        'mephi-specialist-places-2026': ('miccedu-165', 2026),
        'leti-bachelor-places-2026': ('miccedu-247', 2026),
        'leti-specialist-places-2026': ('miccedu-247', 2026),
        'mglu-bachelor-places-2026': ('miccedu-141', 2026),
        'mglu-specialist-places-2026': ('miccedu-141', 2026),
        'mgppu-bachelor-places-2026': ('miccedu-2151', 2026),
        'mgsu-bachelor-plan-2026': ('miccedu-144', 2026),
        'mgsu-specialist-plan-2026': ('miccedu-144', 2026),
        'mgtu-ga-bachelor-plan-2026': ('miccedu-1739', 2026),
        'mgtu-ga-specialist-plan-2026': ('miccedu-1739', 2026),
        'miet-bachelor-plan-2026': ('miccedu-140', 2026),
        'mtuci-01-03-02-1-2026': ('miccedu-1593', 2026),
        'mtuci-02-03-01-2-2026': ('miccedu-1593', 2026),
        'mtuci-09-03-01-3-2026': ('miccedu-1593', 2026),
        'mtuci-09-03-01-4-2026': ('miccedu-1593', 2026),
        'mtuci-09-03-02-5-2026': ('miccedu-1593', 2026),
        'mtuci-09-03-03-6-2026': ('miccedu-1593', 2026),
        'mtuci-09-03-04-7-2026': ('miccedu-1593', 2026),
        'mtuci-10-03-01-8-2026': ('miccedu-1593', 2026),
        'mtuci-10-03-01-9-2026': ('miccedu-1593', 2026),
        'mtuci-10-05-02-10-2026': ('miccedu-1593', 2026),
        'mtuci-11-03-01-11-2026': ('miccedu-1593', 2026),
        'mtuci-11-03-02-12-2026': ('miccedu-1593', 2026),
        'mtuci-11-03-02-13-2026': ('miccedu-1593', 2026),
        'mtuci-15-03-04-14-2026': ('miccedu-1593', 2026),
        'mtuci-27-03-04-15-2026': ('miccedu-1593', 2026),
        'mtuci-38-03-01-16-2026': ('miccedu-1593', 2026),
        'mtuci-38-03-05-17-2026': ('miccedu-1593', 2026),
        'mtuci-42-03-01-18-2026': ('miccedu-1593', 2026),
        'mgppu-specialist-places-2026': ('miccedu-2151', 2026),
        'unecon-bachelor-places-2026': ('miccedu-315', 2026),
        'unecon-specialist-places-2026': ('miccedu-315', 2026),
        'utmn-bachelor-bvo-2026': ('miccedu-302', 2026),
        'utmn-specialist-bvo-2026': ('miccedu-302', 2026),
        'uust-bachelor-places-2026': ('miccedu-666669204', 2026),
        'uust-specialist-places-2026': ('miccedu-666669204', 2026),
        'tversu-bachelor-extramural-plan-2026': ('miccedu-287', 2026),
        'tversu-bachelor-full-time-plan-2026': ('miccedu-287', 2026),
        'tversu-bachelor-part-time-plan-2026': ('miccedu-287', 2026),
        'tversu-specialist-full-time-plan-2026': ('miccedu-287', 2026),
        'udsu-bachelor-places-2026': ('miccedu-303', 2026),
        'udsu-specialist-places-2026': ('miccedu-303', 2026),
        'vstu-bachelor-places-2026': ('miccedu-35', 2026),
        'vsu-bachelor-full-time-kcp-2026': ('miccedu-45', 2026),
        'vsu-specialist-full-time-kcp-2026': ('miccedu-45', 2026),
        'vstu-specialist-places-2026': ('miccedu-35', 2026),
        'vgik-bachelor-places-2026': ('miccedu-1723', 2026),
        'vgik-specialist-places-2026': ('miccedu-1723', 2026),
        'narfu-bachelor-places-2026': ('miccedu-1544', 2026),
        'narfu-specialist-places-2026': ('miccedu-1544', 2026),
        'rghpu-bachelor-places-2026': ('miccedu-159', 2026),
        'rghpu-specialist-places-2026': ('miccedu-159', 2026),
        'rosunimed-bachelor-plan-2026': ('miccedu-1610', 2026),
        'rosunimed-specialist-plan-2026': ('miccedu-1610', 2026),
        'rudn-bachelor-directions-2026': ('miccedu-222', 2026),
        'rudn-specialist-directions-2026': ('miccedu-222', 2026),
        'sfedu-bachelor-extramural-plan-2026': ('miccedu-337', 2026),
        'sfedu-bachelor-full-time-plan-2026': ('miccedu-337', 2026),
        'sfedu-specialist-full-time-plan-2026': ('miccedu-337', 2026),
        'sfu-bachelor-guide-2026': ('miccedu-1507', 2026),
        'sfu-specialist-guide-2026': ('miccedu-1507', 2026),
        'spbftu-bachelor-places-2026': ('miccedu-232', 2026),
        'spbguga-bachelor-places-2026': ('miccedu-1735', 2026),
        'spbguga-specialist-places-2026': ('miccedu-1735', 2026),
        'spbguvm-bachelor-places-2026': ('miccedu-1714', 2026),
        'spbguvm-specialist-places-2026': ('miccedu-1714', 2026),
        'timiryazev-bachelor-programs-2026': ('miccedu-1640', 2026),
        'timiryazev-specialist-programs-2026': ('miccedu-1640', 2026),
        'smtu-bachelor-places-2026': ('miccedu-239', 2026),
        'smtu-specialist-places-2026': ('miccedu-239', 2026),
        'csu-bachelor-extramural-plan-2026': ('miccedu-324', 2026),
        'csu-bachelor-full-time-plan-2026': ('miccedu-324', 2026),
        'csu-bachelor-part-time-plan-2026': ('miccedu-324', 2026),
        'csu-specialist-extramural-plan-2026': ('miccedu-324', 2026),
        'csu-specialist-full-time-plan-2026': ('miccedu-324', 2026),
        'lgtu-bachelor-extramural-kcp-2026': ('miccedu-117', 2026),
        'lgtu-bachelor-full-time-kcp-2026': ('miccedu-117', 2026),
        'lgtu-bachelor-part-time-kcp-2026': ('miccedu-117', 2026),
        'lgtu-specialist-full-time-kcp-2026': ('miccedu-117', 2026),
        'novgu-bachelor-extramural-plan-2026': ('miccedu-173', 2026),
        'novgu-bachelor-full-time-plan-2026': ('miccedu-173', 2026),
        'novgu-bachelor-part-time-plan-2026': ('miccedu-173', 2026),
        'novgu-specialist-full-time-plan-2026': ('miccedu-173', 2026),
        'orel-bachelor-extramural-plan-2026': ('miccedu-191', 2026),
        'orel-bachelor-full-time-plan-2026': ('miccedu-191', 2026),
        'orel-bachelor-part-time-plan-2026': ('miccedu-191', 2026),
        'orel-specialist-extramural-plan-2026': ('miccedu-191', 2026),
        'orel-specialist-full-time-plan-2026': ('miccedu-191', 2026),
        'penzgtu-bachelor-extramural-kcp-2026': ('miccedu-192', 2026),
        'penzgtu-bachelor-full-time-kcp-2026': ('miccedu-192', 2026),
        'penzgtu-bachelor-part-time-kcp-2026': ('miccedu-192', 2026),
        'penzgtu-specialist-full-time-kcp-2026': ('miccedu-192', 2026),
        'pguas-bachelor-extramural-plan-2026': ('miccedu-195', 2026),
        'pguas-bachelor-full-time-plan-2026': ('miccedu-195', 2026),
        'pguas-bachelor-part-time-plan-2026': ('miccedu-195', 2026),
        'pguas-specialist-extramural-plan-2026': ('miccedu-195', 2026),
        'pguas-specialist-full-time-plan-2026': ('miccedu-195', 2026),
        'samgtu-bachelor-extramural-kcp-2026': ('miccedu-252', 2026),
        'samgtu-bachelor-full-time-kcp-2026': ('miccedu-252', 2026),
        'samgtu-bachelor-part-time-kcp-2026': ('miccedu-252', 2026),
        'samgtu-specialist-extramural-kcp-2026': ('miccedu-252', 2026),
        'samgtu-specialist-full-time-kcp-2026': ('miccedu-252', 2026),
        'samgtu-specialist-part-time-kcp-2026': ('miccedu-252', 2026),
        'sseu-bachelor-extramural-plan-2026': ('miccedu-254', 2026),
        'sseu-bachelor-full-time-plan-2026': ('miccedu-254', 2026),
        'sseu-bachelor-part-time-plan-2026': ('miccedu-254', 2026),
        'sseu-specialist-full-time-plan-2026': ('miccedu-254', 2026),
        'sseu-specialist-part-time-plan-2026': ('miccedu-254', 2026),
        'syktsu-bachelor-extramural-kcp-2026': ('miccedu-281', 2026),
        'syktsu-bachelor-full-time-kcp-2026': ('miccedu-281', 2026),
        'syktsu-specialist-full-time-kcp-2026': ('miccedu-281', 2026),
        'tstu-bachelor-extramural-plan-2026': ('miccedu-286', 2026),
        'tstu-bachelor-full-time-plan-2026': ('miccedu-286', 2026),
        'tstu-bachelor-part-time-plan-2026': ('miccedu-286', 2026),
        'tstu-specialist-extramural-plan-2026': ('miccedu-286', 2026),
        'tstu-specialist-full-time-plan-2026': ('miccedu-286', 2026),
        'tsutmb-bachelor-extramural-plan-2026': ('miccedu-284', 2026),
        'tsutmb-bachelor-full-time-plan-2026': ('miccedu-284', 2026),
        'tsutmb-bachelor-part-time-plan-2026': ('miccedu-284', 2026),
        'tsutmb-specialist-extramural-plan-2026': ('miccedu-284', 2026),
        'tsutmb-specialist-full-time-plan-2026': ('miccedu-284', 2026),
        'tsutmb-specialist-part-time-plan-2026': ('miccedu-284', 2026),
        'vlsu-bachelor-extramural-kcp-2026': ('miccedu-30', 2026),
        'vlsu-bachelor-full-time-kcp-2026': ('miccedu-30', 2026),
        'vlsu-bachelor-part-time-kcp-2026': ('miccedu-30', 2026),
        'vlsu-specialist-extramural-kcp-2026': ('miccedu-30', 2026),
        'vlsu-specialist-full-time-kcp-2026': ('miccedu-30', 2026),
        'vlsu-specialist-part-time-kcp-2026': ('miccedu-30', 2026),
        'ystu-bachelor-full-time-kcp-2026': ('miccedu-341', 2026),
        'ystu-specialist-full-time-kcp-2026': ('miccedu-341', 2026),
        'bsu-bachelor-extramural-plan-2026': ('miccedu-27', 2026),
        'bsu-bachelor-full-time-plan-2026': ('miccedu-27', 2026),
        'bsu-bachelor-part-time-plan-2026': ('miccedu-27', 2026),
        'bsu-specialist-full-time-plan-2026': ('miccedu-27', 2026),
        'kostroma-bachelor-extramural-plan-2026': ('miccedu-104', 2026),
        'kostroma-bachelor-full-time-plan-2026': ('miccedu-104', 2026),
        'kostroma-bachelor-part-time-plan-2026': ('miccedu-104', 2026),
        'kostroma-specialist-extramural-plan-2026': ('miccedu-104', 2026),
        'kostroma-specialist-full-time-plan-2026': ('miccedu-104', 2026),
        'psu-bachelor-extramural-kcp-2026': ('miccedu-198', 2026),
        'psu-bachelor-full-time-kcp-2026': ('miccedu-198', 2026),
        'psu-specialist-extramural-kcp-2026': ('miccedu-198', 2026),
        'psu-specialist-full-time-kcp-2026': ('miccedu-198', 2026),
        'togu-bachelor-extramural-places-2026': ('miccedu-288', 2026),
        'togu-bachelor-full-time-places-2026': ('miccedu-288', 2026),
        'togu-bachelor-part-time-places-2026': ('miccedu-288', 2026),
        'togu-specialist-extramural-places-2026': ('miccedu-288', 2026),
        'togu-specialist-full-time-places-2026': ('miccedu-288', 2026),
        'vyatka-bachelor-full-time-kcp-2026': ('miccedu-50', 2026),
        'vyatka-specialist-full-time-kcp-2026': ('miccedu-50', 2026),
        'kubstu-bachelor-extramural-plan-2026': ('miccedu-108', 2026),
        'kubstu-bachelor-full-time-plan-2026': ('miccedu-108', 2026),
        'kubstu-bachelor-part-time-plan-2026': ('miccedu-108', 2026),
        'kubstu-specialist-extramural-plan-2026': ('miccedu-108', 2026),
        'kubstu-specialist-full-time-plan-2026': ('miccedu-108', 2026),
        'kursk-bachelor-plan-2026': ('miccedu-114', 2026),
        'kursk-specialist-plan-2026': ('miccedu-114', 2026),
        'khakassia-bachelor-plan-2026': ('miccedu-322', 2026),
        'spbgu-bachelor-programs-2026': ('miccedu-1771', 2026),
        'spbgu-specialist-programs-2026': ('miccedu-1771', 2026),
        'msu-bachelor-plan-2026': ('miccedu-1725', 2026),
        'msu-specialist-plan-2026': ('miccedu-1725', 2026),
        'zabgu-bachelor-full-time-kcp-2026': ('miccedu-328', 2026),
        'zabgu-specialist-full-time-kcp-2026': ('miccedu-328', 2026),
        'adyg-bachelor-extramural-places-2026': ('miccedu-1', 2026),
        'adyg-bachelor-full-time-places-2026': ('miccedu-1', 2026),
        'adyg-bachelor-part-time-places-2026': ('miccedu-1', 2026),
        'adyg-specialist-full-time-places-2026': ('miccedu-1', 2026),
        'agatu-bachelor-extramural-places-2026': ('miccedu-1742', 2026),
        'agatu-bachelor-full-time-places-2026': ('miccedu-1742', 2026),
        'agatu-specialist-full-time-places-2026': ('miccedu-1742', 2026),
        'agiki-bachelor-extramural-places-2026': ('miccedu-1693', 2026),
        'agiki-bachelor-full-time-places-2026': ('miccedu-1693', 2026),
        'agiki-specialist-full-time-places-2026': ('miccedu-1693', 2026),
        'almet-bachelor-full-time-places-2026': ('miccedu-110154', 2026),
        'altstu-bachelor-extramural-places-2026': ('miccedu-3', 2026),
        'altstu-bachelor-full-time-places-2026': ('miccedu-3', 2026),
        'altstu-bachelor-part-time-places-2026': ('miccedu-3', 2026),
        'altstu-specialist-extramural-places-2026': ('miccedu-3', 2026),
        'altstu-specialist-full-time-places-2026': ('miccedu-3', 2026),
        'amurgma-specialist-full-time-places-2026': ('miccedu-1578', 2026),
        'asau-bachelor-extramural-places-2026': ('miccedu-1682', 2026),
        'asau-bachelor-full-time-places-2026': ('miccedu-1682', 2026),
        'asau-specialist-extramural-places-2026': ('miccedu-1682', 2026),
        'asau-specialist-full-time-places-2026': ('miccedu-1682', 2026),
        'astgmu-specialist-full-time-places-2026': ('miccedu-1718', 2026),
        'bashgmu-bachelor-full-time-places-2026': ('miccedu-1731', 2026),
        'bashgmu-bachelor-part-time-places-2026': ('miccedu-1731', 2026),
        'bashgmu-specialist-full-time-places-2026': ('miccedu-1731', 2026),
        'batip-bachelor-extramural-places-2026': ('miccedu-1822', 2026),
        'batip-bachelor-full-time-places-2026': ('miccedu-1822', 2026),
        'batip-bachelor-part-time-places-2026': ('miccedu-1822', 2026),
        'belgau-bachelor-extramural-places-2026': ('miccedu-1675', 2026),
        'belgau-bachelor-full-time-places-2026': ('miccedu-1675', 2026),
        'belgau-bachelor-part-time-places-2026': ('miccedu-1675', 2026),
        'belgau-specialist-extramural-places-2026': ('miccedu-1675', 2026),
        'belgau-specialist-full-time-places-2026': ('miccedu-1675', 2026),
        'bgpu-bachelor-extramural-places-2026': ('miccedu-21', 2026),
        'bgpu-bachelor-full-time-places-2026': ('miccedu-21', 2026),
        'bgu-bachelor-extramural-places-2026': ('miccedu-12', 2026),
        'bgu-bachelor-full-time-places-2026': ('miccedu-12', 2026),
        'bgu-bachelor-part-time-places-2026': ('miccedu-12', 2026),
        'bgu-specialist-extramural-places-2026': ('miccedu-12', 2026),
        'bgu-specialist-full-time-places-2026': ('miccedu-12', 2026),
        'brstu-bachelor-extramural-places-2026': ('miccedu-23', 2026),
        'brstu-bachelor-full-time-places-2026': ('miccedu-23', 2026),
        'brstu-bachelor-part-time-places-2026': ('miccedu-23', 2026),
        'brstu-specialist-extramural-places-2026': ('miccedu-23', 2026),
        'brstu-specialist-full-time-places-2026': ('miccedu-23', 2026),
        'bryanskstu-bachelor-extramural-places-2026': ('miccedu-25', 2026),
        'bryanskstu-bachelor-full-time-places-2026': ('miccedu-25', 2026),
        'bryanskstu-bachelor-part-time-places-2026': ('miccedu-25', 2026),
        'bryanskstu-specialist-extramural-places-2026': ('miccedu-25', 2026),
        'bryanskstu-specialist-full-time-places-2026': ('miccedu-25', 2026),
        'bspu-akmulla-bachelor-extramural-places-2026': ('miccedu-14', 2026),
        'bspu-akmulla-bachelor-full-time-places-2026': ('miccedu-14', 2026),
        'bspu-akmulla-bachelor-part-time-places-2026': ('miccedu-14', 2026),
        'bspu-akmulla-specialist-full-time-places-2026': ('miccedu-14', 2026),
        'bstu-shukhov-bachelor-extramural-places-2026': ('miccedu-16', 2026),
        'bstu-shukhov-bachelor-full-time-places-2026': ('miccedu-16', 2026),
        'bstu-shukhov-bachelor-part-time-places-2026': ('miccedu-16', 2026),
        'cfuv-bachelor-extramural-places-2026': ('miccedu-113416', 2026),
        'cfuv-bachelor-full-time-places-2026': ('miccedu-113416', 2026),
        'cfuv-specialist-full-time-places-2026': ('miccedu-113416', 2026),
        'dgi-bachelor-extramural-places-2026': ('miccedu-1887', 2026),
        'dgi-bachelor-full-time-places-2026': ('miccedu-1887', 2026),
        'dgmu-specialist-full-time-places-2026': ('miccedu-1558', 2026),
        'dgu-bachelor-full-time-places-2026': ('miccedu-64', 2026),
        'dgu-specialist-full-time-places-2026': ('miccedu-64', 2026),
        'donntu-bachelor-full-time-places-2026': ('miccedu-666669186', 2026),
        'donntu-specialist-full-time-places-2026': ('miccedu-666669186', 2026),
        'gatchina-bachelor-extramural-places-2026': ('miccedu-110180', 2026),
        'gatchina-bachelor-full-time-places-2026': ('miccedu-110180', 2026),
        'gatchina-bachelor-part-time-places-2026': ('miccedu-110180', 2026),
        'ggtu-bachelor-extramural-places-2026': ('miccedu-110454', 2026),
        'ggtu-bachelor-full-time-places-2026': ('miccedu-110454', 2026),
        'ggtu-bachelor-part-time-places-2026': ('miccedu-110454', 2026),
        'gorski-bachelor-extramural-places-2026': ('miccedu-1636', 2026),
        'gorski-bachelor-full-time-places-2026': ('miccedu-1636', 2026),
        'gorski-specialist-extramural-places-2026': ('miccedu-1636', 2026),
        'gorski-specialist-full-time-places-2026': ('miccedu-1636', 2026),
        'gumrf-bachelor-extramural-places-2026': ('miccedu-1707', 2026),
        'gumrf-bachelor-full-time-places-2026': ('miccedu-1707', 2026),
        'gumrf-bachelor-part-time-places-2026': ('miccedu-1707', 2026),
        'gumrf-specialist-extramural-places-2026': ('miccedu-1707', 2026),
        'gumrf-specialist-full-time-places-2026': ('miccedu-1707', 2026),
        'herzen-bachelor-extramural-places-2026': ('miccedu-213', 2026),
        'herzen-bachelor-full-time-places-2026': ('miccedu-213', 2026),
        'herzen-specialist-full-time-places-2026': ('miccedu-213', 2026),
        'ibispb-bachelor-extramural-places-2026': ('miccedu-1824', 2026),
        'ibispb-bachelor-full-time-places-2026': ('miccedu-1824', 2026),
        'ibispb-bachelor-part-time-places-2026': ('miccedu-1824', 2026),
        'ibispb-specialist-extramural-places-2026': ('miccedu-1824', 2026),
        'ibispb-specialist-full-time-places-2026': ('miccedu-1824', 2026),
        'kant-bachelor-full-time-places-2026': ('miccedu-217', 2026),
        'kant-specialist-full-time-places-2026': ('miccedu-217', 2026),
        'kbsu-bachelor-extramural-places-2026': ('miccedu-85', 2026),
        'kbsu-bachelor-full-time-places-2026': ('miccedu-85', 2026),
        'kbsu-bachelor-part-time-places-2026': ('miccedu-85', 2026),
        'kbsu-specialist-extramural-places-2026': ('miccedu-85', 2026),
        'kbsu-specialist-full-time-places-2026': ('miccedu-85', 2026),
        'kirovgma-bachelor-extramural-places-2026': ('miccedu-1586', 2026),
        'kirovgma-specialist-full-time-places-2026': ('miccedu-1586', 2026),
        'kpfu-bachelor-extramural-places-2026': ('miccedu-1519', 2026),
        'kpfu-bachelor-full-time-places-2026': ('miccedu-1519', 2026),
        'kpfu-bachelor-part-time-places-2026': ('miccedu-1519', 2026),
        'kpfu-specialist-full-time-places-2026': ('miccedu-1519', 2026),
        'kubsau-bachelor-extramural-places-2026': ('miccedu-1782', 2026),
        'kubsau-bachelor-full-time-places-2026': ('miccedu-1782', 2026),
        'kubsau-bachelor-part-time-places-2026': ('miccedu-1782', 2026),
        'kubsau-specialist-extramural-places-2026': ('miccedu-1782', 2026),
        'kubsau-specialist-full-time-places-2026': ('miccedu-1782', 2026),
        'kubsau-specialist-part-time-places-2026': ('miccedu-1782', 2026),
        'kubsu-bachelor-extramural-places-2026': ('miccedu-109', 2026),
        'kubsu-bachelor-full-time-places-2026': ('miccedu-109', 2026),
        'kubsu-bachelor-part-time-places-2026': ('miccedu-109', 2026),
        'kubsu-specialist-extramural-places-2026': ('miccedu-109', 2026),
        'kubsu-specialist-full-time-places-2026': ('miccedu-109', 2026),
        'kurskmed-bachelor-full-time-places-2026': ('miccedu-1786', 2026),
        'kurskmed-specialist-full-time-places-2026': ('miccedu-1786', 2026),
        'kuzstu-bachelor-extramural-places-2026': ('miccedu-111', 2026),
        'kuzstu-bachelor-full-time-places-2026': ('miccedu-111', 2026),
        'kuzstu-bachelor-part-time-places-2026': ('miccedu-111', 2026),
        'kuzstu-specialist-extramural-places-2026': ('miccedu-111', 2026),
        'kuzstu-specialist-full-time-places-2026': ('miccedu-111', 2026),
        'kuzstu-specialist-part-time-places-2026': ('miccedu-111', 2026),
        'lgpu-bachelor-full-time-places-2026': ('miccedu-666669193', 2026),
        'lgpu-bachelor-part-time-places-2026': ('miccedu-666669193', 2026),
        'lgpu-specialist-full-time-places-2026': ('miccedu-666669193', 2026),
        'minin-bachelor-extramural-places-2026': ('miccedu-168', 2026),
        'minin-bachelor-full-time-places-2026': ('miccedu-168', 2026),
        'minin-bachelor-part-time-places-2026': ('miccedu-168', 2026),
        'minin-specialist-full-time-places-2026': ('miccedu-168', 2026),
        'molochnoe-bachelor-extramural-places-2026': ('miccedu-1672', 2026),
        'molochnoe-bachelor-full-time-places-2026': ('miccedu-1672', 2026),
        'molochnoe-specialist-full-time-places-2026': ('miccedu-1672', 2026),
        'molochnoe-specialist-part-time-places-2026': ('miccedu-1672', 2026),
        'mordgpi-bachelor-full-time-places-2026': ('miccedu-126', 2026),
        'mspi-bachelor-extramural-paid-2026': ('miccedu-1960', 2026),
        'mspi-bachelor-full-time-kcp-2026': ('miccedu-1960', 2026),
        'mspi-bachelor-full-time-paid-2026': ('miccedu-1960', 2026),
        'mspi-bachelor-part-time-paid-2026': ('miccedu-1960', 2026),
        'ncsa-bachelor-extramural-places-2026': ('miccedu-96', 2026),
        'ncsa-bachelor-full-time-places-2026': ('miccedu-96', 2026),
        'ncsa-bachelor-part-time-places-2026': ('miccedu-96', 2026),
        'ncsa-specialist-extramural-places-2026': ('miccedu-96', 2026),
        'ncsa-specialist-full-time-places-2026': ('miccedu-96', 2026),
        'ncsa-specialist-part-time-places-2026': ('miccedu-96', 2026),
        'nnovcons-bachelor-full-time-places-2026': ('miccedu-1652', 2026),
        'nnovcons-specialist-full-time-places-2026': ('miccedu-1652', 2026),
        'nosu-bachelor-extramural-places-2026': ('miccedu-267', 2026),
        'nosu-bachelor-full-time-places-2026': ('miccedu-267', 2026),
        'nosu-bachelor-part-time-places-2026': ('miccedu-267', 2026),
        'nosu-specialist-full-time-places-2026': ('miccedu-267', 2026),
        'omgpu-bachelor-extramural-places-2026': ('miccedu-182', 2026),
        'omgpu-bachelor-full-time-places-2026': ('miccedu-182', 2026),
        'raikin-bachelor-full-time-places-2026': ('miccedu-112814', 2026),
        'raikin-specialist-full-time-places-2026': ('miccedu-112814', 2026),
        'ranepa-bachelor-extramural-places-2026': ('miccedu-1783', 2026),
        'ranepa-bachelor-full-time-places-2026': ('miccedu-1783', 2026),
        'ranepa-bachelor-part-time-places-2026': ('miccedu-1783', 2026),
        'ranepa-specialist-extramural-places-2026': ('miccedu-1783', 2026),
        'ranepa-specialist-full-time-places-2026': ('miccedu-1783', 2026),
        'ranepa-specialist-part-time-places-2026': ('miccedu-1783', 2026),
        'rea-bachelor-full-time-places-2026': ('miccedu-209', 2026),
        'rea-bachelor-part-time-places-2026': ('miccedu-209', 2026),
        'rea-specialist-full-time-places-2026': ('miccedu-209', 2026),
        'rea-specialist-part-time-places-2026': ('miccedu-209', 2026),
        'rgisi-bachelor-extramural-places-2026': ('miccedu-1722', 2026),
        'rgisi-bachelor-full-time-places-2026': ('miccedu-1722', 2026),
        'rgisi-specialist-extramural-places-2026': ('miccedu-1722', 2026),
        'rgisi-specialist-full-time-places-2026': ('miccedu-1722', 2026),
        'sarcons-bachelor-full-time-places-2026': ('miccedu-1730', 2026),
        'sarcons-specialist-full-time-places-2026': ('miccedu-1730', 2026),
        'siblu-bachelor-extramural-places-2026': ('miccedu-1958', 2026),
        'siblu-bachelor-full-time-places-2026': ('miccedu-1958', 2026),
        'siblu-specialist-full-time-places-2026': ('miccedu-1958', 2026),
        'spbiem-bachelor-extramural-places-2026': ('miccedu-2063', 2026),
        'spbiem-bachelor-full-time-places-2026': ('miccedu-2063', 2026),
        'spbiem-bachelor-part-time-places-2026': ('miccedu-2063', 2026),
        'ssau-bachelor-extramural-places-2026': ('miccedu-251', 2026),
        'ssau-bachelor-full-time-places-2026': ('miccedu-251', 2026),
        'ssau-bachelor-part-time-places-2026': ('miccedu-251', 2026),
        'ssau-specialist-full-time-places-2026': ('miccedu-251', 2026),
        'surgu-bachelor-extramural-places-2026': ('miccedu-110410', 2026),
        'surgu-bachelor-full-time-places-2026': ('miccedu-110410', 2026),
        'surgu-bachelor-part-time-places-2026': ('miccedu-110410', 2026),
        'surgu-specialist-extramural-places-2026': ('miccedu-110410', 2026),
        'surgu-specialist-full-time-places-2026': ('miccedu-110410', 2026),
        'susu-bachelor-extramural-places-2026': ('miccedu-336', 2026),
        'susu-bachelor-full-time-places-2026': ('miccedu-336', 2026),
        'susu-bachelor-part-time-places-2026': ('miccedu-336', 2026),
        'susu-specialist-extramural-places-2026': ('miccedu-336', 2026),
        'susu-specialist-full-time-places-2026': ('miccedu-336', 2026),
        'tpu-bachelor-extramural-places-2026': ('miccedu-296', 2026),
        'tpu-bachelor-full-time-places-2026': ('miccedu-296', 2026),
        'tpu-bachelor-part-time-places-2026': ('miccedu-296', 2026),
        'tpu-specialist-extramural-places-2026': ('miccedu-296', 2026),
        'tpu-specialist-full-time-places-2026': ('miccedu-296', 2026),
        'tsu-bachelor-extramural-places-2026': ('miccedu-294', 2026),
        'tsu-bachelor-full-time-places-2026': ('miccedu-294', 2026),
        'tsu-specialist-extramural-places-2026': ('miccedu-294', 2026),
        'tsu-specialist-full-time-places-2026': ('miccedu-294', 2026),
        'usma-specialist-full-time-places-2026': ('miccedu-1607', 2026),
        'uvauga-bachelor-extramural-places-2026': ('miccedu-1760', 2026),
        'uvauga-bachelor-full-time-places-2026': ('miccedu-1760', 2026),
        'uvauga-specialist-extramural-places-2026': ('miccedu-1760', 2026),
        'uvauga-specialist-full-time-places-2026': ('miccedu-1760', 2026),
        'v-gau-bachelor-extramural-places-2026': ('miccedu-1677', 2026),
        'v-gau-bachelor-full-time-places-2026': ('miccedu-1677', 2026),
        'v-gau-bachelor-part-time-places-2026': ('miccedu-1677', 2026),
        'v-gau-specialist-full-time-places-2026': ('miccedu-1677', 2026),
        'v-gau-specialist-part-time-places-2026': ('miccedu-1677', 2026),
        'vgifk-bachelor-extramural-places-2026': ('miccedu-1762', 2026),
        'vgifk-bachelor-full-time-places-2026': ('miccedu-1762', 2026),
        'vgii-bachelor-extramural-places-2026': ('miccedu-1653', 2026),
        'vgii-bachelor-full-time-places-2026': ('miccedu-1653', 2026),
        'vgii-specialist-full-time-places-2026': ('miccedu-1653', 2026),
        'vgsa-bachelor-extramural-places-2026': ('miccedu-1660', 2026),
        'vgsa-bachelor-full-time-places-2026': ('miccedu-1660', 2026),
        'vgsa-specialist-full-time-places-2026': ('miccedu-1660', 2026),
        'viepp-bachelor-extramural-places-2026': ('miccedu-110167', 2026),
        'viepp-bachelor-full-time-places-2026': ('miccedu-110167', 2026),
        'vlgafk-bachelor-extramural-places-2026': ('miccedu-1741', 2026),
        'vlgafk-bachelor-full-time-places-2026': ('miccedu-1741', 2026),
        'vogu-bachelor-extramural-places-2026': ('miccedu-39', 2026),
        'vogu-bachelor-full-time-places-2026': ('miccedu-39', 2026),
        'vogu-bachelor-part-time-places-2026': ('miccedu-39', 2026),
        'vogu-specialist-extramural-places-2026': ('miccedu-39', 2026),
        'vogu-specialist-full-time-places-2026': ('miccedu-39', 2026),
        'volgmed-bachelor-full-time-places-2026': ('miccedu-1597', 2026),
        'volgmed-specialist-full-time-places-2026': ('miccedu-1597', 2026),
        'volsu-bachelor-extramural-places-2026': ('miccedu-36', 2026),
        'volsu-bachelor-full-time-places-2026': ('miccedu-36', 2026),
        'volsu-bachelor-part-time-places-2026': ('miccedu-36', 2026),
        'volsu-specialist-extramural-places-2026': ('miccedu-36', 2026),
        'volsu-specialist-full-time-places-2026': ('miccedu-36', 2026),
        'vsiep-bachelor-extramural-places-2026': ('miccedu-1991', 2026),
        'vsiep-bachelor-full-time-places-2026': ('miccedu-1991', 2026),
        'vsiep-bachelor-part-time-places-2026': ('miccedu-1991', 2026),
        'yati-bachelor-extramural-places-2026': ('miccedu-1657', 2026),
        'yati-bachelor-full-time-places-2026': ('miccedu-1657', 2026),
        'yati-specialist-extramural-places-2026': ('miccedu-1657', 2026),
        'yati-specialist-full-time-places-2026': ('miccedu-1657', 2026),
    }
    assert all(r['completeness'] == 'partial' for r in reviews)
    assert all(len(r['original_sha256']) == 64 for r in reviews)


def test_hse_2026_review_package_keeps_ids_groups_and_selection_consistent():
    review = next(r for r in load_reviews() if r['key'] == 'hse-bachelor-seats-2026')
    assert review['year'] == 2026 and review['university_id'] == 'miccedu-1766'
    assert len(review['programs']) == 71 == len({p['source_key'] for p in review['programs']})
    assert [item['source_key'] for item in review['selection']] == [p['source_key'] for p in review['programs']]
    assert all(p['code'].split('.')[1] == '03' for p in review['programs'])
    assert all(p['study_form'] in ('full-time', 'part-time') for p in review['programs'])
    groups = [g for p in review['programs'] for g in p['groups']]
    assert len(groups) == 268 == len({g['id'] for g in groups})
    assert all(g['seats'] is not None and g['seats'] >= 0 for g in groups)
    assert all(g['funding'] in ('budget', 'paid') and g['category'] and g['study_form'] for g in groups)
    sums = {key: sum(p['admission_totals'][key] or 0 for p in review['programs'])
            for key in ('budget_total', 'paid_total', 'special_quota', 'target_quota', 'separate_quota', 'paid_foreign')}
    assert sums == dict(budget_total=2762, paid_total=5150, special_quota=286,
                        target_quota=94, separate_quota=316, paid_foreign=206)


def test_hse_2026_specialist_review_package_matches_the_published_specialist_rows():
    review = next(r for r in load_reviews() if r['key'] == 'hse-specialist-seats-2026')
    assert review['level'] == 'specialist' and len(review['programs']) == 2
    assert [p['code'] for p in review['programs']] == ['10.05.01', '52.05.01']
    groups = [g for p in review['programs'] for g in p['groups']]
    assert len(groups) == 7 == len({g['id'] for g in groups})
    sums = {key: sum(p['admission_totals'][key] or 0 for p in review['programs'])
            for key in ('budget_total', 'paid_total', 'special_quota', 'target_quota', 'separate_quota', 'paid_foreign')}
    assert sums == dict(budget_total=45, paid_total=65, special_quota=5,
                        target_quota=1, separate_quota=5, paid_foreign=3)


def test_rudn_2026_review_packages_keep_unique_confirmed_programmes():
    bachelor = next(r for r in load_reviews() if r['key'] == 'rudn-bachelor-directions-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'rudn-specialist-directions-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 130)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 17)
    assert len({p['source_key'] for p in bachelor['programs']}) == 130
    assert len({p['source_key'] for p in specialist['programs']}) == 17
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert sum(len(p['groups']) for p in bachelor['programs']) == 317
    assert sum(len(p['groups']) for p in specialist['programs']) == 48
    groups = [g for p in bachelor['programs'] + specialist['programs'] for g in p['groups']]
    assert len(groups) == len({g['id'] for g in groups})
    assert all(g['seats'] is not None and g['seats'] >= 0 for g in groups)


def test_sfu_2026_review_packages_keep_forms_and_explicit_seat_totals():
    bachelor = next(r for r in load_reviews() if r['key'] == 'sfu-bachelor-guide-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'sfu-specialist-guide-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 115)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 25)
    assert len({p['source_key'] for p in bachelor['programs']}) == 115
    assert len({p['source_key'] for p in specialist['programs']}) == 25
    assert all(len(p['title']) <= 300 and len(p['source_key']) <= 300 for p in bachelor['programs'] + specialist['programs'])
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert all(p['study_form'] in ('full-time', 'part-time', 'extramural') for p in bachelor['programs'] + specialist['programs'])
    assert sum(len(p['groups']) for p in bachelor['programs'] + specialist['programs']) == 140
    for programme in bachelor['programs'] + specialist['programs']:
        totals = programme['admission_totals']
        assert programme['seats'] == (totals['budget_total'] if totals['budget_total'] else totals['paid_total'])
        group, = programme['groups']
        assert (group['funding'], group['category'], group['seats']) == ('paid', 'general', totals['paid_total'])


def test_itmo_2026_program_pages_keep_confirmed_seats_and_unknowns():
    reviews = [r for r in load_reviews() if r['key'].startswith('itmo-')]
    assert len(reviews) == 20
    assert all(r['level'] == 'bachelor' and len(r['programs']) == 1 for r in reviews)
    programs = [r['programs'][0] for r in reviews]
    assert len({p['source_key'] for p in programs}) == 20
    assert all(p['code'].split('.')[1] == '03' for p in programs)
    ai = next(r['programs'][0] for r in reviews if r['key'] == 'itmo-ai-2026')
    assert (ai['seats'], ai['funding'], ai['groups']) == (36, 'budget', [])
    programming = next(r['programs'][0] for r in reviews if r['key'] == 'itmo-programming-2026')
    assert (programming['seats'], programming['funding']) == (144, 'budget')
    assert [(g['category'], g['funding'], g['seats']) for g in programming['groups']] == [
        ('special-quota', 'budget', 18), ('target-quota', 'budget', 5),
        ('separate-quota', 'budget', 18), ('general', 'paid', 140)]
    assert all(p['seats'] is None or p['seats'] >= 0 for p in programs)
    assert all(p['admission_totals'] is not None or p['groups'] == [] for p in programs)
    groups = [g for p in programs for g in p['groups']]
    assert len(groups) == len({g['id'] for g in groups})


def test_nntu_2026_places_keep_head_budget_and_forms():
    bachelor = next(r for r in load_reviews() if r['key'] == 'nntu-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'nntu-specialist-places-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 35)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 8)
    assert len({p['source_key'] for p in bachelor['programs']}) == 35
    assert len({p['source_key'] for p in specialist['programs']}) == 8
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert all(p['funding'] == 'budget' and p['seats'] and p['groups'] == [] for p in bachelor['programs'] + specialist['programs'])
    assert {p['study_form'] for p in bachelor['programs']} == {'full-time', 'part-time'}
    assert all(p['study_form'] is None for p in specialist['programs'])


def test_nsu_2026_places_merge_budget_and_paid_without_inventing_forms():
    bachelor = next(r for r in load_reviews() if r['key'] == 'nsu-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'nsu-specialist-places-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 26)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 4)
    assert len({p['source_key'] for p in bachelor['programs']}) == 26
    assert len({p['source_key'] for p in specialist['programs']}) == 4
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert all(p['code'].rsplit('.', 1)[1] != '00' for p in bachelor['programs'] + specialist['programs'])
    by_title = {p['title']: p for p in bachelor['programs'] + specialist['programs']}
    assert by_title['Математика и компьютерные науки']['admission_totals'] == dict(
        budget_total=60, separate_quota=6, special_quota=6, target_quota=0, paid_total=15)
    assert by_title['Лечебное дело']['admission_totals'] == dict(
        budget_total=60, separate_quota=6, special_quota=6, target_quota=5, paid_total=40)
    part_time = next(p for p in bachelor['programs'] if p['study_form'] == 'part-time')
    assert (part_time['title'], part_time['funding'], part_time['seats']) == ('Психология', 'paid', 40)
    assert [(g['funding'], g['category'], g['seats']) for g in part_time['groups']] == [('paid', 'general', 40)]
    assert all(p['study_form'] is None and p['groups'] == []
               for p in bachelor['programs'] + specialist['programs'] if p is not part_time)
    general_medicine = next(p for p in specialist['programs'] if 'General medicine' in p['title'])
    assert general_medicine['admission_totals'] == dict(paid_total=60)
    assert (general_medicine['funding'], general_medicine['seats']) == ('paid', 60)


def test_isu_2026_places_expand_explicit_forms_and_quota_groups():
    bachelor = next(r for r in load_reviews() if r['key'] == 'isu-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'isu-specialist-places-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 112)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 4)
    assert len({p['source_key'] for p in bachelor['programs']}) == 112
    assert len({p['source_key'] for p in specialist['programs']}) == 4
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert {p['study_form'] for p in bachelor['programs']} == {'full-time', 'part-time', 'extramural'}
    assert all(p['study_form'] is not None for p in specialist['programs'])
    assert sum(len(p['groups']) for p in bachelor['programs'] + specialist['programs']) == 395
    for program in bachelor['programs'] + specialist['programs']:
        totals = program['admission_totals']
        assert all(group['seats'] > 0 for group in program['groups'])
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'budget') == totals['budget_total']
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'paid') == totals['paid_total']
    first = next(p for p in bachelor['programs'] if p['code'] == '27.03.05')
    assert (first['study_form'], first['seats'], first['funding']) == ('full-time', 19, 'budget')
    assert first['admission_totals'] == dict(
        budget_total=19, paid_total=15, special_quota=0, separate_quota=2, target_quota=2)
    assert [(g['funding'], g['category'], g['seats']) for g in first['groups']] == [
        ('budget', 'general', 15), ('budget', 'separate-quota', 2),
        ('budget', 'target-quota', 2), ('paid', 'general', 15)]
    language = next(p for p in bachelor['programs'] if 'иностранный язык' in p['title'].casefold())
    assert language['title'].startswith('Лингвистика')
    assert all(g['study_form'] == language['study_form'] for g in language['groups'])


def test_mari_2026_places_keep_quota_order_continuations_and_paid_conditions():
    bachelor = next(r for r in load_reviews() if r['key'] == 'mari-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'mari-specialist-places-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 79)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 7)
    assert len({p['source_key'] for p in bachelor['programs']}) == 79
    assert len({p['source_key'] for p in specialist['programs']}) == 7
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert {p['study_form'] for p in bachelor['programs']} == {'full-time', 'extramural', 'part-time'}
    assert sum(len(p['groups']) for p in bachelor['programs'] + specialist['programs']) == 350
    for program in bachelor['programs'] + specialist['programs']:
        totals = program['admission_totals']
        assert all(group['seats'] > 0 for group in program['groups'])
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'budget') == totals['budget_total']
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'paid') == totals['paid_total']
    first = next(p for p in bachelor['programs'] if p['code'] == '01.03.01')
    assert first['admission_totals'] == dict(
        budget_total=14, paid_total=26, special_quota=1, separate_quota=2, target_quota=0)
    assert [(g['funding'], g['category'], g['seats']) for g in first['groups']] == [
        ('budget', 'general', 11), ('budget', 'special-quota', 1),
        ('budget', 'separate-quota', 2), ('paid', 'general', 26)]
    continuing = [p for p in bachelor['programs'] if p['code'] == '49.03.02']
    assert {p['study_form'] for p in continuing} == {'full-time', 'extramural'}
    assert len({p['title'] for p in continuing}) == 1
    paid_condition = next(p for p in specialist['programs']
                          if p['code'] == '36.05.01' and p['study_form'] == 'full-time')
    assert paid_condition['admission_totals']['paid_total'] == 30
    assert next(g['seats'] for g in paid_condition['groups'] if g['funding'] == 'paid') == 30


def test_narfu_2026_places_recover_target_gaps_and_campus_duplicates():
    bachelor = next(r for r in load_reviews() if r['key'] == 'narfu-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'narfu-specialist-places-2026')
    assert (bachelor['level'], len(bachelor['programs'])) == ('bachelor', 76)
    assert (specialist['level'], len(specialist['programs'])) == ('specialist', 12)
    assert len({p['source_key'] for p in bachelor['programs']}) == 76
    assert len({p['source_key'] for p in specialist['programs']}) == 12
    assert all(p['code'].split('.')[1] == '03' for p in bachelor['programs'])
    assert all(p['code'].split('.')[1] == '05' for p in specialist['programs'])
    assert {p['study_form'] for p in bachelor['programs']} == {'full-time', 'extramural', 'part-time'}
    assert sum(len(p['groups']) for p in bachelor['programs'] + specialist['programs']) == 371
    for program in bachelor['programs'] + specialist['programs']:
        totals = program['admission_totals']
        assert all(group['seats'] > 0 for group in program['groups'])
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'budget') == totals['budget_total']
        assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'paid') == totals['paid_total']
    first = next(p for p in bachelor['programs'] if p['code'] == '09.03.01' and p['study_form'] == 'full-time')
    assert first['admission_totals'] == dict(
        budget_total=25, paid_total=5, special_quota=3, separate_quota=3, target_quota=2)
    assert [(g['funding'], g['category'], g['seats']) for g in first['groups']] == [
        ('budget', 'general', 17), ('budget', 'special-quota', 3),
        ('budget', 'separate-quota', 3), ('budget', 'target-quota', 2),
        ('paid', 'general', 5)]
    campuses = [p for p in bachelor['programs']
                if p['code'] == '38.03.01' and p['study_form'] == 'full-time']
    assert len(campuses) == 2
    assert len({p['title'] for p in campuses}) == 2
    assert all('кампус:' in p['title'] for p in campuses)


def test_five_added_2026_sources_keep_explicit_places_and_forms():
    reviews = {r['key']: r for r in load_reviews()}
    expected = {
        'kemsu-bachelor-places-2026': (78, 196),
        'kemsu-specialist-places-2026': (12, 26),
        'vstu-bachelor-places-2026': (34, 123),
        'vstu-specialist-places-2026': (7, 26),
        'udsu-bachelor-places-2026': (65, 209),
        'udsu-specialist-places-2026': (8, 24),
        'guap-bachelor-places-2026': (41, 143),
        'guap-specialist-places-2026': (9, 26),
        'guu-bachelor-places-2026': (23, 48),
    }
    for key, (programs, groups) in expected.items():
        review = reviews[key]
        assert len(review['programs']) == programs
        assert sum(len(p['groups']) for p in review['programs']) == groups
        for program in review['programs']:
            totals = program['admission_totals']
            assert all(group['seats'] > 0 for group in program['groups'])
            assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'budget') == totals['budget_total']
            if totals.get('paid_total') is not None:
                assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'paid') == totals['paid_total']
    assert {p['study_form'] for p in reviews['kemsu-bachelor-places-2026']['programs']} == {
        'full-time', 'extramural', 'part-time'}
    assert {p['study_form'] for p in reviews['vstu-bachelor-places-2026']['programs']} == {'full-time'}
    assert {p['study_form'] for p in reviews['guap-bachelor-places-2026']['programs']} == {'full-time'}
    assert {p['study_form'] for p in reviews['guu-bachelor-places-2026']['programs']} == {'full-time', 'part-time'}
    assert all(p['admission_totals'].get('paid_total') is None
               for p in reviews['udsu-bachelor-places-2026']['programs'])
    assert all(len(p['title']) <= 300 for p in reviews['guap-bachelor-places-2026']['programs'])


def test_magtu_and_muctr_2026_sources_keep_explicit_forms_and_paid_columns():
    reviews = {r['key']: r for r in load_reviews()}
    expected = {
        'magtu-bachelor-places-2026': (67, 134),
        'magtu-specialist-places-2026': (14, 22),
        'muctr-bachelor-places-2026': (20, 71),
        'muctr-specialist-places-2026': (4, 20),
    }
    for key, (programs, groups) in expected.items():
        review = reviews[key]
        assert len(review['programs']) == programs
        assert sum(len(p['groups']) for p in review['programs']) == groups
        for program in review['programs']:
            totals = program['admission_totals']
            assert all(group['seats'] > 0 for group in program['groups'])
            assert sum(g['seats'] for g in program['groups'] if g['funding'] == 'budget') == totals['budget_total']
            assert sum(g['seats'] for g in program['groups']
                       if g['funding'] == 'paid' and g['category'] == 'general') == totals['paid_total']
            assert sum(g['seats'] for g in program['groups']
                       if g['category'] == 'foreign-paid') == totals.get('paid_foreign', 0)
    assert {p['study_form'] for p in reviews['magtu-bachelor-places-2026']['programs']} == {
        'full-time', 'part-time', 'extramural'}
    assert {p['study_form'] for p in reviews['muctr-bachelor-places-2026']['programs']} == {
        'full-time', 'extramural'}


def test_mephi_2026_keeps_only_single_direction_group_totals():
    bachelor = next(r for r in load_reviews() if r['key'] == 'mephi-bachelor-places-2026')
    specialist = next(r for r in load_reviews() if r['key'] == 'mephi-specialist-places-2026')
    assert (len(bachelor['programs']), len(specialist['programs'])) == (8, 2)
    assert all(p['groups'] == [] and p['study_form'] is None for p in bachelor['programs'] + specialist['programs'])
    assert all(p['funding'] == 'budget' and p['seats'] == p['admission_totals']['budget_total']
               for p in bachelor['programs'] + specialist['programs'])
    assert all(set(p['admission_totals']) == {'budget_total'}
               for p in bachelor['programs'] + specialist['programs'])


def test_leti_mgppu_and_unecon_2026_sources_keep_explicit_limits():
    reviews = {r['key']: r for r in load_reviews()}
    expected = {
        'leti-bachelor-places-2026': (23, 106),
        'leti-specialist-places-2026': (2, 10),
        'mgppu-bachelor-places-2026': (5, 18),
        'mgppu-specialist-places-2026': (2, 7),
        'unecon-bachelor-places-2026': (19, 0),
        'unecon-specialist-places-2026': (2, 0),
    }
    for key, (programs, groups) in expected.items():
        review = reviews[key]
        assert len(review['programs']) == programs
        assert sum(len(p['groups']) for p in review['programs']) == groups
    assert all(p['study_form'] == 'full-time'
               for p in reviews['leti-bachelor-places-2026']['programs'])
    assert all(p['study_form'] is None and p['groups'] == []
               for p in reviews['unecon-bachelor-places-2026']['programs'])
    assert all(p['funding'] in ('budget', 'paid') for p in reviews['unecon-bachelor-places-2026']['programs'])


ITMO_SEAT = '''<html><body>
<div class="t396__elem" data-elem-type="text" data-field-top-value="239" data-field-left-value="71"><div class="tn-atom">Очная</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="250" data-field-left-value="72"><div class="tn-atom">01.03.02</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="275" data-field-left-value="72"><div class="tn-atom">Прикладная математика и информатика</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="249" data-field-left-value="693"><div class="tn-atom">144</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="249" data-field-left-value="845"><div class="tn-atom">5</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="250" data-field-left-value="979"><div class="tn-atom">18</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="250" data-field-left-value="1108"><div class="tn-atom">18</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="249" data-field-left-value="1238"><div class="tn-atom">140</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="277" data-field-left-value="693"><div class="tn-atom">бюджетных</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="278" data-field-left-value="845"><div class="tn-atom">целевая</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="278" data-field-left-value="979"><div class="tn-atom">особая</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="278" data-field-left-value="1108"><div class="tn-atom">отдельная</div></div>
<div class="t396__elem" data-elem-type="text" data-field-top-value="278" data-field-left-value="1238"><div class="tn-atom">контрактных</div></div>
</body></html>'''


def test_itmo_program_seat_extractor_keeps_quota_and_contract_columns_apart():
    review = dict(university_id='miccedu-234', year=2026, level='bachelor',
                  source_namespace='itmo-programming-2026',
                  program_title='Программирование', program_code='01.03.02')
    record, = EXTRACTORS['itmo-program-seat-2026-v1'](BeautifulSoup(ITMO_SEAT, 'html.parser'), review)
    assert (record['code'], record['study_form'], record['seats']) == ('01.03.02', 'full-time', 144)
    assert record['admission_totals'] == dict(budget_total=144, paid_total=140, special_quota=18,
                                              separate_quota=18, target_quota=5)
    assert [(g['category'], g['funding'], g['seats']) for g in record['groups']] == [
        ('special-quota', 'budget', 18), ('target-quota', 'budget', 5),
        ('separate-quota', 'budget', 18), ('general', 'paid', 140)]
    empty_review = dict(review, program_title='Новая программа')
    empty, = EXTRACTORS['itmo-program-seat-2026-v1'](BeautifulSoup('<html></html>', 'html.parser'), empty_review)
    assert empty['seats'] is None and empty['funding'] is None and empty['admission_totals'] is None
    assert empty['groups'] == []


HSE_SEATS = '''<html><head><title>Количество бюджетных и платных мест в 2026 году</title></head><body>
<table>
<tr><th>Направление подготовки</th><th>Онлайн</th><th>Бюджетные места</th><th>Особое право</th>
<th>Целевая квота</th><th>Отдельная квота</th><th>Места по договорам об оказании платных образовательных услуг</th><th>Места для иностранных граждан, платные места</th></tr>
<tr><td>очная форма обучения</td></tr>
<tr><td>НАПРАВЛЕНИЕ ПОДГОТОВКИ 01.03.01 МАТЕМАТИКА</td></tr>
<tr><td>Математика</td><td></td><td>60</td><td>6</td><td>12 1</td><td>6</td><td>25</td><td>2</td></tr>
<tr><td>СПЕЦИАЛЬНОСТЬ 10.05.01 КОМПЬЮТЕРНАЯ БЕЗОПАСНОСТЬ</td></tr>
<tr><td>Компьютерная безопасность</td><td></td><td>45</td><td>5</td><td>-</td><td>5</td><td>40</td><td>1</td></tr>
<tr><td>очно-заочная форма обучения</td></tr>
<tr><td>НАПРАВЛЕНИЕ ПОДГОТОВКИ 40.03.01 ЮРИСПРУДЕНЦИЯ</td></tr>
<tr><td>Правовое регулирование бизнеса</td><td></td><td>-</td><td>-</td><td>-</td><td>-</td><td>38</td><td>-</td></tr>
</table></body></html>'''


def test_hse_2026_seat_plan_keeps_budget_quotas_and_paid_groups_apart():
    review = dict(university_id='miccedu-1766', year=2026, level='bachelor',
                  source_namespace='hse-bachelor-seats-2026')
    records = EXTRACTORS['hse-seat-plan-2026-v1'](BeautifulSoup(HSE_SEATS, 'html.parser'), review)
    assert [(r['code'], r['title'], r['study_form']) for r in records] == [
        ('01.03.01', 'Математика', 'full-time'),
        ('40.03.01', 'Правовое регулирование бизнеса', 'part-time'),
    ]
    assert records[0]['admission_totals'] == dict(budget_total=60, special_quota=6, target_quota=12,
        separate_quota=6, paid_total=25, paid_foreign=2, online=False)
    assert [(g['category'], g['funding'], g['seats']) for g in records[0]['groups']] == [
        ('special-right', 'budget', 6), ('target-quota', 'budget', 12), ('separate-quota', 'budget', 6),
        ('general', 'paid', 25), ('foreign-paid', 'paid', 2)]
    assert all(len(g['id']) == 36 for r in records for g in r['groups'])
    changed = dict(review, year=2027)
    with pytest.raises(ValueError, match='campaign_mismatch'):
        EXTRACTORS['hse-seat-plan-2026-v1'](BeautifulSoup(HSE_SEATS, 'html.parser'), changed)


@pytest.mark.parametrize(('change', 'error'), [
    ('archive', 'catalog_campaign_mismatch'),
    ('branch', 'catalog_university_scope_mismatch'),
    ('form', 'catalog_campaign_mismatch'),
    ('profile', 'catalog_program_identity_ambiguous'),
    ('placement', 'catalog_source_structure_changed'),
    (None, None),
])
def test_pdf_requires_the_approved_admission_scope(monkeypatch, change, error):
    import pypdf

    byte_fixture = b'synthetic PDF input, page content supplied by test'
    review = next(r for r in load_reviews() if r['key'] == 'nntu-metallurgy-2027')
    review['original_sha256'] = hashlib.sha256(byte_fixture).hexdigest()
    cover = ('Нижегородский государственный технический университет им. Р.Е. Алексеева\n'
             'Кафедра «Металлургические технологии и оборудование»')
    admission = ('В 2027 году проводится приём для ОЧНОГО обучения по следующим образовательным программам:\n'
                 'Бакалавриат 22.03.02 «Металлургия»\nПрофиль «Производство и сбыт металлопродукции»\n'
                 'Магистратура 22.04.02 «Металлургия»')
    if change == 'archive':
        admission = admission.replace('2027', '2026')
    if change == 'branch':
        cover = 'Иной филиал того же университета'
    if change == 'form':
        admission = admission.replace('ОЧНОГО', 'ЗАОЧНОГО')
    if change == 'profile':
        admission = admission.replace('Производство и сбыт металлопродукции', 'Иной профиль')
    if change == 'placement':
        admission = admission.replace('Бакалавриат', 'Перечень программ: Бакалавриат')
    monkeypatch.setattr(pypdf, 'PdfReader', lambda *a, **kw: SimpleNamespace(is_encrypted=False,
        pages=[SimpleNamespace(extract_text=lambda: cover), SimpleNamespace(extract_text=lambda: admission)]))
    if error:
        with pytest.raises(ValueError, match=error):
            extract_reviewed(byte_fixture, review)
    else:
        assert extract_reviewed(byte_fixture, review) == review['programs']


def test_bmstu_2026_reviews_keep_aggregate_places_without_invented_groups():
    reviews = [r for r in load_reviews() if r['university_id'] == 'miccedu-147']
    assert len(reviews) == 52
    assert all(r['content_type'] == 'application/json' for r in reviews)
    assert all(len(r['programs']) == 1 and not r['programs'][0]['groups'] for r in reviews)
    assert all(r['programs'][0]['study_form'] == 'full-time' for r in reviews)
    assert all(len(r['programs'][0]['code']) == 8 for r in reviews)
    assert sum(p['code'].split('.')[1] == '05' for r in reviews for p in r['programs']) == 17
    assert sum(p['admission_totals']['budget_total'] for r in reviews for p in r['programs']) == 3753
    assert sum(p['admission_totals']['paid_total'] for r in reviews for p in r['programs']) == 2167
    assert all(set(p['admission_totals']) == {'budget_total', 'paid_total'}
               for r in reviews for p in r['programs'])
    assert len({p['source_key'] for r in reviews for p in r['programs']}) == 52


def test_json_source_requires_pinned_bytes_and_exact_reviewed_facts():
    payload = {'additional': {'code': '09.03.02', 'name': 'Тестовая программа',
                              'qualification': 'бакалавр', 'oldPoints': {'2026': {'budget': 1}}},
               'places': [{'title': 'Бюджетных', 'count': 12}, {'title': 'Платных', 'count': 3}],
               'price': [{'studyForm': 'Очная'}]}
    body = json.dumps(payload, ensure_ascii=False).encode()
    review = dict(university_id='miccedu-147', year=2026, level='bachelor',
                  program_code='09.03.02', program_title='Тестовая программа',
                  content_type='application/json', extractor_version='bmstu-major-2026-v1',
                  original_sha256=hashlib.sha256(body).hexdigest(),
                  selection=[dict(source_key='09.03.02:Тестовая программа')])
    review['programs'] = bmstu_major_2026(payload, review)
    result = extract_reviewed(body, review)
    assert result[0]['admission_totals'] == {'budget_total': 12, 'paid_total': 3}
    assert (result[0]['funding'], result[0]['seats'], result[0]['groups']) == ('budget', 12, [])
    with pytest.raises(ValueError, match='catalog_original_hash_mismatch'):
        extract_reviewed(body + b' ', review)
    multi_form = deepcopy(payload)
    multi_form['price'].append({'studyForm': 'Заочная'})
    with pytest.raises(ValueError, match='catalog_source_structure_changed'):
        bmstu_major_2026(multi_form, review)
    no_2026 = deepcopy(payload)
    no_2026['additional']['oldPoints'] = {'2025': {'budget': 1}}
    with pytest.raises(ValueError, match='catalog_campaign_mismatch'):
        bmstu_major_2026(no_2026, review)


def test_mirea_2026_reviews_split_budget_quotas_and_paid_places():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-134'}
    assert set(reviews) == {'mirea-fulltime-bachelor-2026', 'mirea-fulltime-specialist-2026',
                            'mirea-parttime-bachelor-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'mirea-fulltime-bachelor-2026': (81, 321),
        'mirea-fulltime-specialist-2026': (16, 51),
        'mirea-parttime-bachelor-2026': (2, 2),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    groups = [g for p in programmes for g in p['groups']]
    assert len(programmes) == 99 and len(groups) == 374 == len({g['id'] for g in groups})
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 2963
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 7780
    assert sum(g['seats'] for g in groups) == 10742
    assert sum(g['seats'] for g in groups if g['funding'] == 'budget') == 2962
    assert sum(g['seats'] for g in groups if g['funding'] == 'paid') == 7780
    conflicts = [p for p in programmes if set(p['admission_totals']) == {'budget_total', 'paid_total'}]
    assert len(conflicts) == 3
    assert all(p['groups'] and all(g['funding'] == 'paid' for g in p['groups']) for p in conflicts)
    assert all(g['category'] in {'general', 'special-quota', 'separate-quota', 'target-quota'} for g in groups)
    assert all(g['study_form'] in {'full-time', 'part-time'} for g in groups)


def test_miit_and_madi_2026_reviews_keep_reconciled_totals_only():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1566', 'miccedu-132')}
    assert set(reviews) == {'miit-bachelor-places-2026', 'miit-specialist-places-2026',
                            'madi-bachelor-places-2026', 'madi-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'miit-bachelor-places-2026': (38, 0),
        'miit-specialist-places-2026': (22, 0),
        'madi-bachelor-places-2026': (23, 0),
        'madi-specialist-places-2026': (7, 0),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 90
    assert all(p['groups'] == [] for p in programmes)
    assert all(set(p['admission_totals']) == {'budget_total', 'paid_total'} for p in programmes)
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 3255
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 3842
    assert {p['study_form'] for p in programmes} == {'full-time', 'part-time', 'extramural'}
    assert all('Дополнительный набор' not in p['title'] for p in programmes)

def test_mgsu_and_miet_2026_reviews_keep_budget_only():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-144', 'miccedu-140')}
    assert set(reviews) == {'mgsu-bachelor-plan-2026', 'mgsu-specialist-plan-2026',
                            'miet-bachelor-plan-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'mgsu-bachelor-plan-2026': (11, 39),
        'mgsu-specialist-plan-2026': (2, 8),
        'miet-bachelor-plan-2026': (21, 0),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 34
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 3135
    assert all('paid_total' not in p['admission_totals'] for p in programmes)
    assert all(set(p['admission_totals']) == {'budget_total'} for p in
               reviews['miet-bachelor-plan-2026']['programs'])
    assert all(set(p['admission_totals']) ==
               {'budget_total', 'target_quota', 'separate_quota', 'special_quota'}
               for p in reviews['mgsu-bachelor-plan-2026']['programs'] +
               reviews['mgsu-specialist-plan-2026']['programs'])
    groups = [g for p in programmes for g in p['groups']]
    assert len(groups) == 47
    assert all(g['funding'] == 'budget' for g in groups)
    assert sum(g['seats'] for g in groups) == 2169
    assert all(g['category'] in {'general', 'special-quota', 'separate-quota', 'target-quota'}
               for g in groups)
    assert all('(МФ)' not in p['title'] and not p['title'].endswith(' МФ') for p in programmes)
    miet = {p['source_key']: p for p in reviews['miet-bachelor-plan-2026']['programs']}
    assert miet['11.03.03:Конструирование и технология электронных средств:full-time']['seats'] == 50
    assert miet['38.03.02:Менеджмент:full-time']['seats'] == 5
    assert miet['38.03.02:Менеджмент:part-time']['seats'] == 1


def test_mgtu_ga_and_timiryazev_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1739', 'miccedu-1640')}
    assert set(reviews) == {'mgtu-ga-bachelor-plan-2026', 'mgtu-ga-specialist-plan-2026',
                            'timiryazev-bachelor-programs-2026',
                            'timiryazev-specialist-programs-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals'].get('paid_total') or 0 for p in r['programs']))
            for key, r in reviews.items()} == {
        'mgtu-ga-bachelor-plan-2026': (14, 49, 330, 456),
        'mgtu-ga-specialist-plan-2026': (5, 23, 219, 33),
        'timiryazev-bachelor-programs-2026': (50, 0, 1686, 0),
        'timiryazev-specialist-programs-2026': (3, 0, 188, 0),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 72
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 2423
    assert sum(p['admission_totals'].get('paid_total') or 0 for p in programmes) == 489

    mgtu = reviews['mgtu-ga-bachelor-plan-2026']['programs']
    assert {p['study_form'] for p in mgtu} == {'full-time', 'extramural'}
    assert all(set(p['admission_totals']) ==
               {'budget_total', 'paid_total', 'target_quota', 'separate_quota',
                'special_quota'} for p in mgtu)
    first = next(p for p in mgtu if p['code'] == '20.03.01')
    assert first['admission_totals'] == {
        'budget_total': 20, 'paid_total': 7, 'target_quota': 0,
        'separate_quota': 2, 'special_quota': 2}
    paid_only = [p for p in mgtu if p['study_form'] == 'extramural']
    assert len(paid_only) == 4
    assert all(p['funding'] == 'paid' and p['admission_totals']['budget_total'] == 0
               for p in paid_only)
    assert sum(p['seats'] for p in paid_only) == 380
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in programmes
               if 'paid_total' in p['admission_totals'])
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'paid') ==
               p['admission_totals']['paid_total'] for p in programmes
               if 'paid_total' in p['admission_totals'])

    timiryazev = [p for key in ('timiryazev-bachelor-programs-2026',
                                'timiryazev-specialist-programs-2026')
                  for p in reviews[key]['programs']]
    assert all(set(p['admission_totals']) == {'budget_total'} for p in timiryazev)
    assert all(p['funding'] == 'budget' and p['seats'] > 0 and p['groups'] == []
               for p in timiryazev)
    assert {p['study_form'] for p in timiryazev} == {'full-time'}


def test_rosunimed_and_mglu_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1610', 'miccedu-141')}
    assert set(reviews) == {'rosunimed-bachelor-plan-2026',
                            'rosunimed-specialist-plan-2026',
                            'mglu-bachelor-places-2026', 'mglu-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals'].get('budget_total') or 0 for p in r['programs']),
                  sum(p['admission_totals'].get('paid_total') or 0 for p in r['programs']))
            for key, r in reviews.items()} == {
        'rosunimed-bachelor-plan-2026': (4, 14, 34, 0),
        'rosunimed-specialist-plan-2026': (6, 23, 731, 0),
        'mglu-bachelor-places-2026': (15, 13, 628, 480),
        'mglu-specialist-places-2026': (2, 0, 118, 80),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 27
    assert sum(p['admission_totals'].get('budget_total') or 0 for p in programmes) == 1511
    assert sum(p['admission_totals'].get('paid_total') or 0 for p in programmes) == 560

    rosunimed = [p for key in ('rosunimed-bachelor-plan-2026',
                               'rosunimed-specialist-plan-2026')
                 for p in reviews[key]['programs']]
    assert {p['study_form'] for p in rosunimed} <= {'full-time', 'extramural'}
    assert all(set(p['admission_totals']) ==
               {'budget_total', 'special_quota', 'separate_quota', 'target_quota'}
               for p in rosunimed)
    assert all(sum(g['seats'] for g in p['groups']) == p['admission_totals']['budget_total']
               for p in rosunimed)
    lechenie = next(p for p in rosunimed if p['code'] == '31.05.01')
    assert lechenie['seats'] == 362
    assert lechenie['admission_totals'] == {
        'budget_total': 362, 'special_quota': 37, 'separate_quota': 37,
        'target_quota': 190}

    mglu = [p for key in ('mglu-bachelor-places-2026', 'mglu-specialist-places-2026')
            for p in reviews[key]['programs']]
    formed = [p for p in mglu if p['study_form'] is not None]
    assert len(formed) == 3 and {p['study_form'] for p in formed} == {
        'full-time', 'part-time', 'extramural'}
    assert all(p['groups'] for p in formed)
    assert all(p['groups'] == [] for p in mglu if p['study_form'] is None)
    linguistics = next(p for p in formed if p['study_form'] == 'full-time')
    assert (linguistics['seats'], linguistics['admission_totals']['paid_total']) == (341, 243)
    assert [g['category'] for g in linguistics['groups']] == [
        'general', 'special-quota', 'separate-quota', 'target-quota', 'general']
    assert sum(g['seats'] for g in linguistics['groups'] if g['funding'] == 'budget') == 341
    assert sum(g['seats'] for g in linguistics['groups'] if g['funding'] == 'paid') == 243
    paid_only = [p for p in mglu if p['funding'] == 'paid']
    assert len(paid_only) == 3 and sum(p['seats'] for p in paid_only) == 55


def test_marhi_and_rghpu_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-133', 'miccedu-159')}
    assert set(reviews) == {'marhi-bachelor-plan-2026',
                            'rghpu-bachelor-places-2026',
                            'rghpu-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'marhi-bachelor-plan-2026': (3, 0, 175, 0),
        'rghpu-bachelor-places-2026': (4, 0, 179, 134),
        'rghpu-specialist-places-2026': (3, 0, 85, 55),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 10
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 439
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 189
    assert all(p['groups'] == [] for p in programmes)

    marhi = reviews['marhi-bachelor-plan-2026']['programs']
    assert {p['study_form'] for p in marhi} == {'full-time', 'part-time'}
    budget = [p for p in marhi if p['admission_totals'] is not None]
    assert {(p['code'], p['seats']) for p in budget} == {('07.03.01', 163), ('07.03.03', 12)}
    part_time = next(p for p in marhi if p['study_form'] == 'part-time')
    assert part_time['seats'] is None and part_time['funding'] is None
    assert part_time['admission_totals'] is None
    assert all(set(p['admission_totals']) == {'budget_total'} for p in budget)

    rghpu = [p for key in ('rghpu-bachelor-places-2026', 'rghpu-specialist-places-2026')
             for p in reviews[key]['programs']]
    assert {p['study_form'] for p in rghpu} == {None}
    assert all(set(p['admission_totals']) ==
               {'budget_total', 'special_quota', 'separate_quota', 'target_quota',
                'paid_total'} for p in rghpu)
    assert {p['code']: (p['admission_totals']['budget_total'],
                        p['admission_totals']['target_quota'],
                        p['admission_totals']['special_quota'],
                        p['admission_totals']['separate_quota'],
                        p['admission_totals']['paid_total']) for p in rghpu} == {
        '54.03.01': (108, 1, 16, 16, 105),
        '54.03.02': (49, 0, 6, 6, 21),
        '54.03.04': (12, 1, 2, 2, 3),
        '50.03.04': (10, 0, 1, 1, 5),
        '54.05.01': (46, 0, 6, 6, 28),
        '54.05.02': (13, 0, 2, 2, 7),
        '54.05.03': (26, 0, 3, 3, 20),
    }
    design = next(p for p in rghpu if p['code'] == '54.03.01')
    assert design['seats'] == 108
    assert design['admission_totals'] == {
        'budget_total': 108, 'special_quota': 16, 'separate_quota': 16,
        'target_quota': 1, 'paid_total': 105}


def test_declared_single_byte_html_charset_is_decoded():
    from app.catalog.program_catalog_review import decode_html

    declared = '<meta charset="windows-1251">Привет'.encode('cp1251')
    assert decode_html(declared) == '<meta charset="windows-1251">Привет'
    assert decode_html('Привет'.encode('utf-8')) == 'Привет'


def test_vgik_and_gitis_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1723', 'miccedu-1717')}
    assert set(reviews) == {'vgik-bachelor-places-2026', 'vgik-specialist-places-2026',
                            'gitis-bachelor-places-2026', 'gitis-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'vgik-bachelor-places-2026': (2, 8, 36, 14),
        'vgik-specialist-places-2026': (9, 39, 190, 116),
        'gitis-bachelor-places-2026': (8, 34, 57, 38),
        'gitis-specialist-places-2026': (31, 101, 168, 217),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 50
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 451
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 385

    gitis = [p for key in ('gitis-bachelor-places-2026', 'gitis-specialist-places-2026')
             for p in reviews[key]['programs']]
    assert {p['study_form'] for p in gitis} == {'full-time', 'extramural'}
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in gitis)
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'paid') ==
               p['admission_totals']['paid_total'] for p in gitis)
    course = next(p for p in gitis if p['code'] == '55.05.04'
                  and p['study_form'] == 'extramural'
                  and 'Дьяченко' in p['title'])
    assert course['admission_totals'] == {
        'budget_total': 5, 'paid_total': 12, 'special_quota': 1,
        'separate_quota': 1, 'target_quota': 0}

    vgik = [p for key in ('vgik-bachelor-places-2026', 'vgik-specialist-places-2026')
            for p in reviews[key]['programs']]
    assert {p['study_form'] for p in vgik} == {'full-time', 'extramural'}
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in vgik)
    direction = next(p for p in vgik if p['code'] == '55.05.01')
    assert direction['title'] == 'Режиссура кино и телевидения'
    assert direction['admission_totals'] == {
        'budget_total': 69, 'paid_total': 31, 'special_quota': 9,
        'separate_quota': 9, 'target_quota': 0}
    second = [g for g in direction['groups'] if g['category'] == 'second-higher']
    assert len(second) == 1 and second[0]['seats'] == 22
    drama = next(p for p in vgik if p['code'] == '52.03.06'
                 and p['study_form'] == 'full-time')
    assert drama['seats'] == 21 and drama['admission_totals']['paid_total'] == 4


def test_mosconsv_and_smtu_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1647', 'miccedu-239')}
    assert set(reviews) == {'mosconsv-specialist-places-2026',
                            'smtu-bachelor-places-2026',
                            'smtu-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'mosconsv-specialist-places-2026': (5, 23, 224, 72),
        'smtu-bachelor-places-2026': (22, 80, 1072, 604),
        'smtu-specialist-places-2026': (4, 18, 300, 68),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 31
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 1596
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 744

    mosconsv = reviews['mosconsv-specialist-places-2026']['programs']
    assert {p['study_form'] for p in mosconsv} == {'full-time'}
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in mosconsv)
    conduct = next(p for p in mosconsv if p['code'] == '53.05.01')
    assert conduct['admission_totals'] == {
        'budget_total': 155, 'paid_total': 52, 'special_quota': 18,
        'separate_quota': 18, 'target_quota': 6}
    assert conduct['seats'] == 155
    composition = next(p for p in mosconsv if p['code'] == '53.05.06')
    assert composition['admission_totals']['budget_total'] == 8
    groups = {g['id']: g for g in composition['groups']}
    assert groups['119f4acb-5288-5c8f-9e85-f2a51e0aea65']['category'] == 'general'
    assert groups['119f4acb-5288-5c8f-9e85-f2a51e0aea65']['seats'] == 5
    assert groups['4d48ace2-805b-5783-9708-767c2907ff12']['category'] == 'second-higher'
    assert groups['4d48ace2-805b-5783-9708-767c2907ff12']['seats'] == 1
    assert groups['4d48ace2-805b-5783-9708-767c2907ff12']['title'] == 'Композиция · второе высшее'
    assert sum(g['seats'] for g in composition['groups'] if g['funding'] == 'budget') == 8

    smtu = [p for key in ('smtu-bachelor-places-2026', 'smtu-specialist-places-2026')
            for p in reviews[key]['programs']]
    assert {p['study_form'] for p in smtu} == {'full-time', 'part-time', 'extramural'}
    budget = [p for p in smtu if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    paid_only = [p for p in smtu if p['funding'] == 'paid']
    assert len(paid_only) == 6
    assert all(set(p['admission_totals']) == {'paid_total'} and p['seats'] ==
               p['admission_totals']['paid_total'] for p in paid_only)
    assert {(p['code'], p['study_form'], p['seats']) for p in paid_only} == {
        ('29.03.04', 'full-time', 29), ('40.03.01', 'full-time', 50),
        ('38.03.01', 'part-time', 24), ('40.03.01', 'part-time', 24),
        ('26.03.02', 'extramural', 50), ('40.03.01', 'extramural', 25)}
    informatics = next(p for p in smtu if p['code'] == '09.03.01')
    assert informatics['admission_totals'] == {
        'budget_total': 174, 'paid_total': 60, 'special_quota': 18,
        'separate_quota': 18, 'target_quota': 15}
    ship = next(p for p in smtu if p['code'] == '26.05.01')
    assert ship['admission_totals']['budget_total'] == 106
    assert ship['admission_totals']['paid_total'] == 20


def test_mosconsv_extractor_splits_second_higher_from_general_group(monkeypatch):
    import app.catalog.program_catalog_review as review_module
    monkeypatch.setattr(review_module, 'MOSCONSV_EXPECTED', {'specialist': (1, 8, 5)})
    header = ('<tr><th></th><th></th><th></th><th></th><th></th>'
              '<th>Контрольные цифры приема (КЦП)</th><th></th><th>С оплатой обучения</th></tr>')
    row = ('<tr><td>1</td><td>2</td><td>53.05.06 Композиция</td><td>очная</td>'
           '<td>13</td><td>8</td><td>6</td><td>0</td><td>1</td><td>1</td><td>0</td><td>0</td><td>5</td></tr>')
    empty = '<tr><td></td></tr>'
    tables = ['<table>' + header + row + empty * 6 + '</table>']
    tables += ['<table><tr><td></td></tr></table>'] * 7
    html = ('<p>Количество мест для приёма. Высшее образование - Специалитет</p>' + ''.join(tables))
    review = dict(university_id='miccedu-1647', year=2026, level='specialist',
                  source_namespace='mosconsv-specialist-places-2026')
    records = review_module.mosconsv_places_2026(BeautifulSoup(html, 'html.parser'), review)
    assert len(records) == 1 and records[0]['admission_totals']['budget_total'] == 8
    groups = records[0]['groups']
    assert [(g['id'], g['category'], g['seats']) for g in groups] == [
        ('119f4acb-5288-5c8f-9e85-f2a51e0aea65', 'general', 5),
        ('6cff7865-d708-595b-993c-e1e10e0bded3', 'special-quota', 1),
        ('a63f7655-5c5b-5c7c-bbee-cee2fd1377db', 'separate-quota', 1),
        ('4d48ace2-805b-5783-9708-767c2907ff12', 'second-higher', 1),
        ('5a956cf6-1a13-5eb6-bc5a-79d0789447ff', 'general', 5),
    ]


def test_spbguga_and_spbftu_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] in ('miccedu-1735', 'miccedu-232')}
    assert set(reviews) == {'spbguga-bachelor-places-2026',
                            'spbguga-specialist-places-2026',
                            'spbftu-bachelor-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'spbguga-bachelor-places-2026': (5, 17, 227, 0),
        'spbguga-specialist-places-2026': (1, 4, 240, 0),
        'spbftu-bachelor-places-2026': (65, 189, 1018, 1429),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 71
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 1485
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 1429

    guga = [p for key in ('spbguga-bachelor-places-2026',
                          'spbguga-specialist-places-2026')
            for p in reviews[key]['programs']]
    assert {p['study_form'] for p in guga} == {'full-time'}
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in guga)
    flagship = next(p for p in guga if p['code'] == '25.05.05')
    assert flagship['admission_totals'] == {
        'budget_total': 240, 'special_quota': 26, 'separate_quota': 30,
        'target_quota': 40}
    transport = next(p for p in guga if p['code'] == '23.03.01')
    assert transport['admission_totals'] == {
        'budget_total': 109, 'special_quota': 11, 'separate_quota': 11,
        'target_quota': 0}

    ftu = reviews['spbftu-bachelor-places-2026']['programs']
    assert {p['study_form'] for p in ftu} == {'full-time', 'extramural', 'part-time'}
    assert sum(1 for p in ftu if p['study_form'] == 'full-time') == 33
    assert sum(1 for p in ftu if p['study_form'] == 'extramural') == 25
    assert sum(1 for p in ftu if p['study_form'] == 'part-time') == 7
    budget = [p for p in ftu if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    paid_only = [p for p in ftu if p['funding'] == 'paid']
    assert all(set(p['admission_totals']) == {'paid_total'} and p['seats'] ==
               p['admission_totals']['paid_total'] for p in paid_only)
    construction = next(p for p in ftu if p['code'] == '08.03.01'
                        and p['study_form'] == 'full-time')
    assert construction['seats'] == construction['admission_totals']['paid_total'] == 25
    part_time = next(p for p in ftu if p['code'] == '08.03.01'
                     and p['study_form'] == 'part-time')
    assert part_time['seats'] == 50
    energy = next(p for p in ftu if p['code'] == '13.03.01'
                  and p['study_form'] == 'full-time')
    assert energy['admission_totals']['budget_total'] == 35
    assert energy['admission_totals']['paid_total'] == 15


def test_spbguvm_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] == 'miccedu-1714'}
    assert set(reviews) == {'spbguvm-bachelor-places-2026',
                            'spbguvm-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'spbguvm-bachelor-places-2026': (5, 18, 105, 190),
        'spbguvm-specialist-places-2026': (3, 15, 440, 800),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 8
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 545
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 990
    assert {p['study_form'] for p in programmes} == {'full-time', 'extramural', 'part-time'}
    budget = [p for p in programmes if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    part_time = next(p for p in programmes if p['code'] == '36.03.01'
                     and p['study_form'] == 'part-time')
    assert part_time['funding'] == 'paid'
    assert part_time['seats'] == part_time['admission_totals']['paid_total'] == 20
    veterinary = next(p for p in programmes if p['code'] == '36.05.01'
                      and p['study_form'] == 'full-time')
    assert veterinary['admission_totals'] == {
        'budget_total': 386, 'paid_total': 500, 'special_quota': 39,
        'separate_quota': 39, 'target_quota': 149}
    biology = next(p for p in programmes if p['code'] == '06.03.01')
    assert biology['admission_totals']['budget_total'] == 25
    assert biology['admission_totals']['paid_total'] == 40


def test_gikit_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] == 'miccedu-1738'}
    assert set(reviews) == {'gikit-bachelor-places-2026',
                            'gikit-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'gikit-bachelor-places-2026': (14, 41, 87, 269),
        'gikit-specialist-places-2026': (12, 49, 99, 184),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 26
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 186
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 453
    assert {p['study_form'] for p in programmes} == {'full-time', 'part-time', 'extramural'}
    budget = [p for p in programmes if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    paid_only = [p for p in programmes if p['funding'] == 'paid']
    assert {(p['code'], p['study_form'], p['seats']) for p in paid_only} == {
        ('09.03.02', 'full-time', 16), ('50.03.01', 'full-time', 22),
        ('50.03.01', 'extramural', 25), ('52.03.06', 'extramural', 60),
        ('55.05.04', 'extramural', 15)}
    directing = [p for p in programmes if p['code'] == '55.05.01']
    assert len(directing) == 5
    assert len({p['title'] for p in directing}) == 5
    assert all(any(g['category'] == 'second-higher' for g in p['groups'])
               for p in directing)
    sound = next(p for p in programmes if p['code'] == '55.05.02')
    assert sound['admission_totals'] == {
        'budget_total': 16, 'paid_total': 14, 'special_quota': 2,
        'separate_quota': 2, 'target_quota': 1}


def test_uust_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews()
               if r['university_id'] == 'miccedu-666669204'}
    assert set(reviews) == {'uust-bachelor-places-2026', 'uust-specialist-places-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'uust-bachelor-places-2026': (183, 505, 2777, 3230),
        'uust-specialist-places-2026': (39, 99, 443, 580),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 222
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 3220
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 3810
    assert {p['study_form'] for p in programmes} == {'full-time', 'part-time', 'extramural'}
    budget = [p for p in programmes if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    paid_only = [p for p in programmes if p['funding'] == 'paid']
    assert all(set(p['admission_totals']) == {'paid_total'} and p['seats'] ==
               p['admission_totals']['paid_total'] for p in paid_only)
    first = next(p for p in programmes if p['code'] == '01.03.02')
    assert first['admission_totals'] == {
        'budget_total': 125, 'paid_total': 2, 'special_quota': 13,
        'separate_quota': 13, 'target_quota': 5}


def test_asu_2026_reviews_reconcile_published_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-4'}
    assert set(reviews) == {
        'asu-bachelor-full-time-2026', 'asu-specialist-full-time-2026',
        'asu-bachelor-extramural-2026', 'asu-specialist-extramural-2026',
        'asu-bachelor-part-time-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'asu-bachelor-full-time-2026': (52, 219, 1186, 876),
        'asu-specialist-full-time-2026': (8, 31, 126, 227),
        'asu-bachelor-extramural-2026': (25, 89, 370, 451),
        'asu-specialist-extramural-2026': (7, 10, 29, 205),
        'asu-bachelor-part-time-2026': (2, 2, 0, 22),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 94
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 1711
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 1781
    assert {p['study_form'] for p in programmes} == {'full-time', 'extramural', 'part-time'}
    budget = [p for p in programmes if p['funding'] == 'budget']
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in budget)
    part_time = reviews['asu-bachelor-part-time-2026']['programs']
    assert all(p['funding'] == 'paid' and set(p['admission_totals']) == {'paid_total'}
               for p in part_time)
    regional = next(p for p in programmes if p['code'] == '41.03.01'
                    and p['study_form'] == 'full-time')
    assert regional['admission_totals'] == {
        'budget_total': 5, 'paid_total': 19, 'special_quota': 1,
        'separate_quota': 1, 'target_quota': 0}


def test_utmn_2026_reviews_keep_only_unambiguous_rows():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-302'}
    assert set(reviews) == {'utmn-bachelor-bvo-2026', 'utmn-specialist-bvo-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'utmn-bachelor-bvo-2026': (48, 0, 1397, 1875),
        'utmn-specialist-bvo-2026': (5, 0, 194, 186),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 53
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1591
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 2061
    assert {p['study_form'] for p in programmes} == {None}
    assert all(p['groups'] == [] for p in programmes)
    assert all(p['funding'] == 'budget' and p['seats'] ==
               p['admission_totals']['budget_total'] for p in programmes)
    first = next(p for p in programmes if p['code'] == '20.03.01')
    assert first['admission_totals'] == {
        'budget_total': 25, 'paid_total': 15, 'special_quota': 3,
        'separate_quota': 5, 'target_quota': 0}


def test_bsu_2026_reviews_keep_only_unambiguous_rows():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-17'}
    assert set(reviews) == {'bsu-bachelor-kcp-2026', 'bsu-specialist-kcp-2026'}
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'bsu-bachelor-kcp-2026': (17, 593),
        'bsu-specialist-kcp-2026': (8, 353),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 25
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 946
    assert {p['study_form'] for p in programmes} == {None}
    assert all(p['groups'] == [] and p['funding'] == 'budget' for p in programmes)
    exact = next(p for p in programmes if p['code'] == '03.03.02')
    assert exact['admission_totals'] == {
        'budget_total': 25, 'special_quota': 3, 'separate_quota': 3,
        'target_quota': 0}


def test_vsu_2026_reviews_use_reconstructed_full_time_titles():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-45'}
    assert set(reviews) == {'vsu-bachelor-full-time-kcp-2026',
                            'vsu-specialist-full-time-kcp-2026'}
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'vsu-bachelor-full-time-kcp-2026': (45, 1443),
        'vsu-specialist-full-time-kcp-2026': (10, 169),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 55
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1612
    assert {p['study_form'] for p in programmes} == {'full-time'}
    assert all(p['groups'] == [] and p['funding'] == 'budget' for p in programmes)
    first = next(p for p in programmes if p['code'] == '03.03.03')
    assert first['seats'] == 42
    assert len(first['title']) > 5


def test_nstu_2026_reviews_reconcile_three_study_forms():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-177'}
    assert set(reviews) == {
        'nstu-bachelor-full-time-plan-2026', 'nstu-specialist-full-time-plan-2026',
        'nstu-bachelor-extramural-plan-2026', 'nstu-bachelor-part-time-plan-2026',
        'nstu-specialist-part-time-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'nstu-bachelor-full-time-plan-2026': (50, 1942, 2851, 346),
        'nstu-specialist-full-time-plan-2026': (5, 149, 152, 26),
        'nstu-bachelor-extramural-plan-2026': (11, 153, 395, 64),
        'nstu-bachelor-part-time-plan-2026': (3, 8, 60, 6),
        'nstu-specialist-part-time-plan-2026': (1, 0, 20, 2),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 70
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 2252
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 3478
    assert sum(len(p['groups']) for p in programmes) == 444
    exact = next(p for p in programmes
                 if p['code'] == '09.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 145, 'paid_total': 201, 'special_quota': 15,
        'separate_quota': 15, 'target_quota': 3}
    assert len(exact['groups']) == 9
    paid_only = next(p for p in programmes
                     if p['code'] == '24.05.07' and p['study_form'] == 'part-time')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 20
    assert all(p['groups'] for p in programmes)


def test_petrsu_2026_reviews_use_total_minus_paid_as_budget():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-199'}
    assert set(reviews) == {
        'petrsu-bachelor-full-time-kcp-2026', 'petrsu-specialist-full-time-kcp-2026',
        'petrsu-bachelor-part-time-kcp-2026', 'petrsu-bachelor-extramural-kcp-2026',
        'petrsu-specialist-extramural-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'petrsu-bachelor-full-time-kcp-2026': (54, 1034, 398, 215),
        'petrsu-specialist-full-time-kcp-2026': (6, 270, 296, 23),
        'petrsu-bachelor-part-time-kcp-2026': (4, 20, 87, 7),
        'petrsu-bachelor-extramural-kcp-2026': (19, 145, 178, 49),
        'petrsu-specialist-extramural-kcp-2026': (1, 0, 29, 1),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 84
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1469
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 988
    assert sum(len(p['groups']) for p in programmes) == 295
    exact = next(p for p in programmes
                 if p['code'] == '05.03.06' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 15, 'paid_total': 5, 'special_quota': 2,
        'separate_quota': 2, 'target_quota': 1}
    assert len(exact['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '21.05.04' and p['study_form'] == 'extramural')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 29
    assert paid_only['admission_totals']['budget_total'] == 0


def test_kgsu_2026_reviews_reconcile_target_lists_and_paid_forms():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-112'}
    assert set(reviews) == {
        'kgsu-bachelor-full-time-plan-2026', 'kgsu-specialist-full-time-plan-2026',
        'kgsu-bachelor-part-time-plan-2026', 'kgsu-bachelor-extramural-plan-2026',
        'kgsu-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'kgsu-bachelor-full-time-plan-2026': (43, 832, 261, 180),
        'kgsu-specialist-full-time-plan-2026': (7, 129, 68, 23),
        'kgsu-bachelor-part-time-plan-2026': (3, 0, 92, 3),
        'kgsu-bachelor-extramural-plan-2026': (29, 0, 1230, 29),
        'kgsu-specialist-extramural-plan-2026': (3, 0, 68, 3),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 85
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 961
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 1719
    assert sum(len(p['groups']) for p in programmes) == 238
    exact = next(p for p in programmes
                 if p['code'] == '01.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 19, 'paid_total': 5, 'special_quota': 2,
        'separate_quota': 2, 'target_quota': 4}
    assert len(exact['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '09.03.04' and p['study_form'] == 'extramural')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 80
    assert paid_only['admission_totals']['budget_total'] == 0
    assert len(paid_only['groups']) == 1


def test_ivgu_2026_reviews_keep_pdf_totals_without_invented_groups():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-76'}
    assert set(reviews) == {
        'ivgu-bachelor-full-time-kcp-2026', 'ivgu-specialist-full-time-kcp-2026',
        'ivgu-bachelor-part-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'ivgu-bachelor-full-time-kcp-2026': (21, 329, 0, 0),
        'ivgu-specialist-full-time-kcp-2026': (1, 20, 0, 0),
        'ivgu-bachelor-part-time-kcp-2026': (1, 5, 0, 0),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 23
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 354
    assert all(p['groups'] == [] for p in programmes)
    assert all((p['admission_totals'] or {}).get('paid_total') in (None, 0)
               for p in programmes)
    exact = next(p for p in programmes
                 if p['code'] == '01.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals']['budget_total'] == 14
    assert exact['funding'] == 'budget' and exact['seats'] == 14
    assert 'Математика, алгоритмы и анализ данных' in exact['title']


def test_ispu_2026_reviews_join_extramural_paid_and_split_levels():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-78'}
    assert set(reviews) == {
        'ispu-bachelor-full-time-places-2026', 'ispu-specialist-full-time-places-2026',
        'ispu-bachelor-extramural-places-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'ispu-bachelor-full-time-places-2026': (31, 677, 354, 136),
        'ispu-specialist-full-time-places-2026': (2, 122, 30, 9),
        'ispu-bachelor-extramural-places-2026': (17, 64, 362, 33),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 50
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 863
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 746
    assert sum(len(p['groups']) for p in programmes) == 178
    specialist = next(p for p in programmes
                      if p['code'] == '14.05.02'
                      and 'Проектирование и эксплуатация' in p['title'])
    assert specialist['admission_totals'] == {
        'budget_total': 90, 'paid_total': 20, 'special_quota': 9,
        'separate_quota': 9, 'target_quota': 11}
    assert len(specialist['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '09.03.04' and p['study_form'] == 'extramural')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 25
    assert paid_only['admission_totals']['budget_total'] == 0


def test_kgasu_2026_reviews_use_programme_rows_not_profile_subtotals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-86'}
    assert set(reviews) == {
        'kgasu-bachelor-full-time-kcp-2026', 'kgasu-specialist-full-time-kcp-2026',
        'kgasu-bachelor-extramural-kcp-2026', 'kgasu-bachelor-part-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'kgasu-bachelor-full-time-kcp-2026': (14, 807, 709, 57),
        'kgasu-specialist-full-time-kcp-2026': (1, 117, 30, 5),
        'kgasu-bachelor-extramural-kcp-2026': (2, 20, 105, 5),
        'kgasu-bachelor-part-time-kcp-2026': (1, 25, 335, 4),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 18
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 969
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 1179
    assert sum(len(p['groups']) for p in programmes) == 71
    exact = next(p for p in programmes
                 if p['code'] == '08.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 415, 'paid_total': 217, 'special_quota': 42,
        'separate_quota': 42, 'target_quota': 30}
    assert len(exact['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '08.03.01' and p['study_form'] == 'part-time')
    assert paid_only['admission_totals']['paid_total'] == 335
    assert paid_only['admission_totals']['budget_total'] == 25


def test_isuct_2026_review_uses_only_the_full_time_block():
    review, = [r for r in load_reviews() if r['university_id'] == 'miccedu-77']
    assert review['key'] == 'isuct-bachelor-full-time-plan-2026'
    assert review['study_form'] == 'full-time'
    programmes = review['programs']
    assert len(programmes) == 15
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 506
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 265
    assert sum(len(p['groups']) for p in programmes) == 55
    assert {p['study_form'] for p in programmes} == {'full-time'}
    exact = next(p for p in programmes if p['code'] == '18.03.01'
                 and p['title'].startswith('Химическая технология —'))
    assert exact['admission_totals'] == {
        'budget_total': 160, 'paid_total': 30, 'special_quota': 16,
        'separate_quota': 16, 'target_quota': 37}
    assert len(exact['groups']) == 5
    foreign = next(p for p in programmes if p['code'] == '04.03.01'
                   and 'для иностранных граждан' in p['title'])
    assert foreign['funding'] == 'paid' and foreign['seats'] == 50
    assert foreign['admission_totals']['budget_total'] == 0
    assert all('ОЧНО-ЗАОЧНАЯ' not in p['title'] for p in programmes)


def test_csu_2026_reviews_reconcile_published_totals_and_exclude_branches():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-324'}
    assert set(reviews) == {
        'csu-bachelor-full-time-plan-2026', 'csu-bachelor-part-time-plan-2026',
        'csu-bachelor-extramural-plan-2026', 'csu-specialist-full-time-plan-2026',
        'csu-specialist-extramural-plan-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'csu-bachelor-full-time-plan-2026': (53, 0, 798, 1122),
        'csu-bachelor-part-time-plan-2026': (17, 0, 7, 711),
        'csu-bachelor-extramural-plan-2026': (19, 0, 169, 706),
        'csu-specialist-full-time-plan-2026': (19, 0, 131, 467),
        'csu-specialist-extramural-plan-2026': (7, 0, 0, 255),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(set(p['admission_totals']) == {'budget_total', 'paid_total'}
                   for p in review['programs'])
        assert all(p['groups'] == [] for p in review['programs'])
        assert all('филиал' not in p['title'].casefold() for p in review['programs'])
    first = next(p for p in reviews['csu-bachelor-full-time-plan-2026']['programs']
                 if p['code'] == '01.03.02')
    assert first['admission_totals'] == {'budget_total': 64, 'paid_total': 20}
    assert (first['funding'], first['seats']) == ('budget', 64)


def test_vlsu_2026_reviews_keep_only_single_row_directions():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-30'}
    assert set(reviews) == {
        'vlsu-bachelor-full-time-kcp-2026', 'vlsu-bachelor-part-time-kcp-2026',
        'vlsu-bachelor-extramural-kcp-2026', 'vlsu-specialist-full-time-kcp-2026',
        'vlsu-specialist-part-time-kcp-2026', 'vlsu-specialist-extramural-kcp-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'vlsu-bachelor-full-time-kcp-2026': (42, 0, 795, 635),
        'vlsu-bachelor-part-time-kcp-2026': (3, 0, 0, 536),
        'vlsu-bachelor-extramural-kcp-2026': (22, 0, 0, 1026),
        'vlsu-specialist-full-time-kcp-2026': (4, 0, 41, 85),
        'vlsu-specialist-part-time-kcp-2026': (2, 0, 0, 58),
        'vlsu-specialist-extramural-kcp-2026': (1, 0, 0, 16),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(p['groups'] == [] for p in review['programs'])
        assert all('МИВлГУ' not in p['title'] for p in review['programs'])
    full_time = next(p for p in reviews['vlsu-bachelor-full-time-kcp-2026']['programs']
                     if p['code'] == '01.03.02')
    assert full_time['admission_totals'] == {'budget_total': 18, 'paid_total': 7}
    assert all(set(p['admission_totals']) == {'paid_total'}
               for p in reviews['vlsu-bachelor-part-time-kcp-2026']['programs'])


def test_syktsu_2026_reviews_reconcile_quota_groups():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-281'}
    assert set(reviews) == {
        'syktsu-bachelor-full-time-kcp-2026', 'syktsu-bachelor-extramural-kcp-2026',
        'syktsu-specialist-full-time-kcp-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['target_quota'] for p in r['programs']))
            for key, r in reviews.items()} == {
        'syktsu-bachelor-full-time-kcp-2026': (41, 145, 736, 148),
        'syktsu-bachelor-extramural-kcp-2026': (9, 30, 149, 9),
        'syktsu-specialist-full-time-kcp-2026': (3, 11, 102, 52),
    }
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert all('paid_total' not in p['admission_totals'] for p in programmes)
    assert all(sum(g['seats'] for g in p['groups'] if g['funding'] == 'budget') ==
               p['admission_totals']['budget_total'] for p in programmes)
    assert all(g['category'] in {'general', 'special-quota', 'separate-quota', 'target-quota'}
               for p in programmes for g in p['groups'])
    bachelor = next(p for p in reviews['syktsu-bachelor-full-time-kcp-2026']['programs']
                    if p['code'] == '01.03.02')
    assert bachelor['admission_totals'] == {
        'budget_total': 30, 'separate_quota': 4, 'special_quota': 3, 'target_quota': 2}
    assert [(g['category'], g['seats']) for g in bachelor['groups']] == [
        ('general', 21), ('special-quota', 3), ('separate-quota', 4), ('target-quota', 2)]
    specialist = next(p for p in reviews['syktsu-specialist-full-time-kcp-2026']['programs']
                      if p['code'] == '31.05.01')
    assert specialist['title'] == 'Лечебное дело'
    assert specialist['admission_totals'] == {
        'budget_total': 58, 'separate_quota': 7, 'special_quota': 6, 'target_quota': 42}


def test_samgtu_2026_reviews_split_forms_and_keep_published_quotas():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-252'}
    assert set(reviews) == {
        'samgtu-bachelor-full-time-kcp-2026', 'samgtu-bachelor-part-time-kcp-2026',
        'samgtu-bachelor-extramural-kcp-2026', 'samgtu-specialist-full-time-kcp-2026',
        'samgtu-specialist-part-time-kcp-2026', 'samgtu-specialist-extramural-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'samgtu-bachelor-full-time-kcp-2026': (45, 1760, 1065, 192),
        'samgtu-bachelor-part-time-kcp-2026': (6, 0, 863, 6),
        'samgtu-bachelor-extramural-kcp-2026': (11, 0, 926, 11),
        'samgtu-specialist-full-time-kcp-2026': (9, 200, 225, 33),
        'samgtu-specialist-part-time-kcp-2026': (1, 0, 18, 1),
        'samgtu-specialist-extramural-kcp-2026': (2, 0, 430, 2),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 74
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1960
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 3527
    assert sum(len(p['groups']) for p in programmes) == 245
    exact = next(p for p in programmes
                 if p['code'] == '01.03.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 30, 'paid_total': 10, 'special_quota': 3,
        'separate_quota': 3, 'target_quota': 2}
    assert len(exact['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '09.03.04' and p['study_form'] == 'extramural')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 110
    assert paid_only['admission_totals']['budget_total'] == 0
    assert len(paid_only['groups']) == 1


def test_sseu_2026_reviews_keep_budget_paid_and_foreign_parts():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-254'}
    assert set(reviews) == {
        'sseu-bachelor-full-time-plan-2026', 'sseu-bachelor-part-time-plan-2026',
        'sseu-bachelor-extramural-plan-2026', 'sseu-specialist-full-time-plan-2026',
        'sseu-specialist-part-time-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum((p['admission_totals'].get('paid_foreign') or 0)
                      for p in r['programs']))
            for key, r in reviews.items()} == {
        'sseu-bachelor-full-time-plan-2026': (11, 116, 822, 35),
        'sseu-bachelor-part-time-plan-2026': (9, 63, 559, 10),
        'sseu-bachelor-extramural-plan-2026': (1, 0, 101, 0),
        'sseu-specialist-full-time-plan-2026': (3, 3, 297, 0),
        'sseu-specialist-part-time-plan-2026': (2, 0, 177, 0),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(p['groups'] == [] for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 26
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 182
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 1956
    exact = next(p for p in programmes
                 if p['title'] == 'Туризм' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 16, 'paid_total': 90, 'paid_foreign': 10}
    assert exact['funding'] == 'budget' and exact['seats'] == 16
    paid_only = next(p for p in programmes
                     if p['title'] == 'Бизнес-информатика'
                     and p['study_form'] == 'full-time')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 28
    assert paid_only['admission_totals']['budget_total'] == 0


def test_penzgtu_2026_reviews_publish_only_the_text_budget_plan():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-192'}
    assert set(reviews) == {
        'penzgtu-bachelor-full-time-kcp-2026', 'penzgtu-bachelor-part-time-kcp-2026',
        'penzgtu-bachelor-extramural-kcp-2026', 'penzgtu-specialist-full-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum((p['admission_totals'].get('paid_total') or 0)
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'penzgtu-bachelor-full-time-kcp-2026': (12, 359, 0, 0),
        'penzgtu-bachelor-part-time-kcp-2026': (1, 20, 0, 0),
        'penzgtu-bachelor-extramural-kcp-2026': (9, 126, 0, 0),
        'penzgtu-specialist-full-time-kcp-2026': (1, 25, 0, 0),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 23
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 530
    assert all(p['groups'] == [] for p in programmes)
    assert all(p['admission_totals'].get('paid_total') is None for p in programmes)
    exact = next(p for p in programmes
                 if p['code'] == '09.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {'budget_total': 24}
    assert exact['funding'] == 'budget' and exact['seats'] == 24
    specialist = next(p for p in programmes
                      if p['code'] == '09.05.01' and p['study_form'] == 'full-time')
    assert specialist['admission_totals'] == {'budget_total': 25}


def test_pguas_2026_reviews_use_live_speciality_quotas_without_branches():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-195'}
    assert set(reviews) == {
        'pguas-bachelor-full-time-plan-2026', 'pguas-bachelor-part-time-plan-2026',
        'pguas-bachelor-extramural-plan-2026', 'pguas-specialist-full-time-plan-2026',
        'pguas-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'pguas-bachelor-full-time-plan-2026': (15, 527, 443, 43),
        'pguas-bachelor-part-time-plan-2026': (3, 4, 140, 6),
        'pguas-bachelor-extramural-plan-2026': (4, 40, 200, 10),
        'pguas-specialist-full-time-plan-2026': (2, 73, 60, 7),
        'pguas-specialist-extramural-plan-2026': (1, 25, 50, 4),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 25
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 669
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 893
    assert sum(len(p['groups']) for p in programmes) == 70
    exact = next(p for p in programmes
                 if p['code'] == '21.03.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 39, 'paid_total': 30, 'special_quota': 3,
        'separate_quota': 5, 'target_quota': 1}
    assert len(exact['groups']) == 5
    assert exact['funding'] == 'budget' and exact['seats'] == 39
    paid_only = next(p for p in programmes
                     if p['code'] == '07.03.04' and p['study_form'] == 'full-time')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 60
    assert paid_only['admission_totals']['budget_total'] == 0
    assert len(paid_only['groups']) == 1


def test_tstu_2026_reviews_reconcile_profile_quotas_and_paid_forms():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-286'}
    assert set(reviews) == {
        'tstu-bachelor-full-time-plan-2026', 'tstu-bachelor-part-time-plan-2026',
        'tstu-bachelor-extramural-plan-2026', 'tstu-specialist-full-time-plan-2026',
        'tstu-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'tstu-bachelor-full-time-plan-2026': (28, 616, 401, 109),
        'tstu-bachelor-part-time-plan-2026': (4, 0, 190, 4),
        'tstu-bachelor-extramural-plan-2026': (13, 51, 675, 22),
        'tstu-specialist-full-time-plan-2026': (2, 45, 15, 9),
        'tstu-specialist-extramural-plan-2026': (1, 14, 25, 4),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 48
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 726
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 1306
    assert sum(len(p['groups']) for p in programmes) == 148
    exact = next(p for p in programmes
                 if p['code'] == '04.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 20, 'paid_total': 5, 'special_quota': 2,
        'separate_quota': 2, 'target_quota': 2}
    assert len(exact['groups']) == 5
    paid_only = next(p for p in programmes
                     if p['code'] == '08.03.01' and p['study_form'] == 'part-time'
                     and 'Автомобильные дороги' in p['title'])
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 30
    assert paid_only['admission_totals'] == {'paid_total': 30}
    assert len(paid_only['groups']) == 1


def test_ystu_2026_kcp_reviews_keep_only_published_budget_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-341'}
    assert set(reviews) == {
        'ystu-bachelor-full-time-kcp-2026', 'ystu-specialist-full-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'ystu-bachelor-full-time-kcp-2026': (18, 588, 0, 0),
        'ystu-specialist-full-time-kcp-2026': (3, 92, 0, 0),
    }
    for review in reviews.values():
        assert review['study_form'] == 'full-time'
        assert {p['study_form'] for p in review['programs']} == {'full-time'}
        assert all(set(p['admission_totals']) == {'budget_total'}
                   for p in review['programs'])
        assert all(p['groups'] == [] for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 21
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 680
    assert all(p['funding'] == 'budget' and p['seats'] == p['admission_totals']['budget_total']
               for p in programmes)
    exact = next(p for p in programmes
                 if p['code'] == '04.05.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {'budget_total': 25}
    assert exact['seats'] == 25 and exact['groups'] == []


def test_lgtu_2026_budget_reviews_keep_published_quota_groups_only():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-117'}
    assert set(reviews) == {
        'lgtu-bachelor-full-time-kcp-2026', 'lgtu-specialist-full-time-kcp-2026',
        'lgtu-bachelor-part-time-kcp-2026', 'lgtu-bachelor-extramural-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'lgtu-bachelor-full-time-kcp-2026': (19, 442, 0, 59),
        'lgtu-specialist-full-time-kcp-2026': (3, 85, 0, 9),
        'lgtu-bachelor-part-time-kcp-2026': (6, 147, 0, 18),
        'lgtu-bachelor-extramural-kcp-2026': (1, 10, 0, 4),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all('paid_total' not in (p['admission_totals'] or {})
                   for p in review['programs'])
        for program in review['programs']:
            totals = program['admission_totals']
            assert program['seats'] == totals['budget_total']
            assert (totals['budget_total'] == totals['special_quota']
                    + totals['separate_quota'] + totals['target_quota']
                    + sum(g['seats'] for g in program['groups']
                          if g['funding'] == 'budget' and g['category'] == 'general'))
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 29
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 684
    assert sum(len(p['groups']) for p in programmes) == 90
    exact = next(p for p in programmes
                 if p['code'] == '01.03.04' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 50, 'special_quota': 5, 'separate_quota': 5,
        'target_quota': 0}
    assert len(exact['groups']) == 3
    extramural = next(p for p in programmes
                      if p['code'] == '13.03.02' and p['study_form'] == 'extramural')
    assert extramural['admission_totals'] == {
        'budget_total': 10, 'special_quota': 1, 'separate_quota': 1,
        'target_quota': 2}
    assert len(extramural['groups']) == 4


def test_tsutmb_2026_reviews_keep_published_budget_and_paid_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-284'}
    assert set(reviews) == {
        'tsutmb-bachelor-full-time-plan-2026', 'tsutmb-bachelor-part-time-plan-2026',
        'tsutmb-bachelor-extramural-plan-2026', 'tsutmb-specialist-full-time-plan-2026',
        'tsutmb-specialist-part-time-plan-2026', 'tsutmb-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'tsutmb-bachelor-full-time-plan-2026': (28, 480, 260, 19),
        'tsutmb-bachelor-part-time-plan-2026': (2, 0, 39, 2),
        'tsutmb-bachelor-extramural-plan-2026': (5, 63, 100, 5),
        'tsutmb-specialist-full-time-plan-2026': (14, 106, 1138, 14),
        'tsutmb-specialist-part-time-plan-2026': (1, 0, 20, 1),
        'tsutmb-specialist-extramural-plan-2026': (2, 0, 52, 2),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(set(p['admission_totals']) <= {'budget_total', 'paid_total'}
                   for p in review['programs'])
        assert all(g['funding'] == 'paid' and g['category'] == 'general'
                   for p in review['programs'] for g in p['groups'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 52
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 649
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 1609
    assert sum(len(p['groups']) for p in programmes) == 43
    exact = next(p for p in programmes
                 if p['code'] == '31.05.01' and p['study_form'] == 'full-time'
                 and p['title'].startswith('Лечебное дело'))
    assert exact['admission_totals'] == {'budget_total': 58, 'paid_total': 100}
    assert len(exact['groups']) == 1 and exact['groups'][0]['seats'] == 100
    paid_only = next(p for p in programmes
                     if p['code'] == '34.03.01' and p['study_form'] == 'part-time')
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 25
    assert paid_only['admission_totals'] == {'budget_total': 0, 'paid_total': 25}


def test_orel_2026_reviews_reconcile_head_university_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-191'}
    assert set(reviews) == {
        'orel-bachelor-full-time-plan-2026',
        'orel-bachelor-part-time-plan-2026',
        'orel-bachelor-extramural-plan-2026',
        'orel-specialist-full-time-plan-2026',
        'orel-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'orel-bachelor-full-time-plan-2026': (55, 834, 544, 226),
        'orel-bachelor-part-time-plan-2026': (1, 0, 15, 1),
        'orel-bachelor-extramural-plan-2026': (8, 27, 215, 14),
        'orel-specialist-full-time-plan-2026': (11, 107, 97, 40),
        'orel-specialist-extramural-plan-2026': (1, 0, 20, 1),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['url'] == review['final_url']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 76
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 968
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 891
    assert sum(len(p['groups']) for p in programmes) == 282
    exact = next(p for p in programmes
                 if p['code'] == '01.03.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 13, 'paid_total': 5, 'target_quota': 1,
        'special_quota': 2, 'separate_quota': 2, 'paid_foreign': 0}
    assert [(g['funding'], g['category'], g['seats']) for g in exact['groups']] == [
        ('budget', 'general', 8), ('budget', 'special-quota', 2),
        ('budget', 'separate-quota', 2), ('budget', 'target-quota', 1),
        ('paid', 'general', 5)]
    paid_only = next(p for p in programmes
                     if p['code'] == '19.03.02' and p['study_form'] == 'part-time')
    assert (paid_only['funding'], paid_only['seats']) == ('paid', 15)
    assert paid_only['admission_totals']['budget_total'] == 0


def test_novgu_2026_reviews_reconcile_the_published_budget_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-173'}
    assert set(reviews) == {
        'novgu-bachelor-full-time-plan-2026',
        'novgu-bachelor-part-time-plan-2026',
        'novgu-bachelor-extramural-plan-2026',
        'novgu-specialist-full-time-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'novgu-bachelor-full-time-plan-2026': (52, 1252, 180),
        'novgu-bachelor-part-time-plan-2026': (1, 15, 3),
        'novgu-bachelor-extramural-plan-2026': (13, 153, 42),
        'novgu-specialist-full-time-plan-2026': (5, 252, 16),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['url'] == review['final_url']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all('paid_total' not in p['admission_totals'] for p in review['programs'])
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 71
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1672
    assert sum(len(p['groups']) for p in programmes) == 241
    exact = next(p for p in programmes
                 if p['code'] == '01.03.01' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 15, 'target_quota': 0,
        'special_quota': 2, 'separate_quota': 2}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 11), ('special-quota', 2), ('separate-quota', 2)]


def test_kostroma_2026_reviews_reconcile_head_university_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-104'}
    assert set(reviews) == {
        'kostroma-bachelor-full-time-plan-2026',
        'kostroma-specialist-full-time-plan-2026',
        'kostroma-bachelor-part-time-plan-2026',
        'kostroma-bachelor-extramural-plan-2026',
        'kostroma-specialist-extramural-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'kostroma-bachelor-full-time-plan-2026': (36, 658, 430, 120),
        'kostroma-specialist-full-time-plan-2026': (1, 0, 25, 1),
        'kostroma-bachelor-part-time-plan-2026': (1, 0, 35, 1),
        'kostroma-bachelor-extramural-plan-2026': (12, 110, 212, 35),
        'kostroma-specialist-extramural-plan-2026': (1, 0, 28, 1),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['url'] == review['final_url']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 51
    assert sum((p['admission_totals'] or {}).get('budget_total') or 0
               for p in programmes) == 768
    assert sum((p['admission_totals'] or {}).get('paid_total') or 0
               for p in programmes) == 730
    assert sum(len(p['groups']) for p in programmes) == 158
    assert not any(p['code'] in ('15.03.00', '38.03.00') for p in programmes)
    assert len([p for p in programmes
                if p['code'] == '44.03.05' and p['study_form'] == 'full-time']) == 9
    exact = next(p for p in programmes
                 if p['code'] == '01.03.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 16, 'special_quota': 2, 'target_quota': 3,
        'separate_quota': 2, 'paid_total': 10}
    assert [(g['funding'], g['category'], g['seats']) for g in exact['groups']] == [
        ('budget', 'general', 9), ('budget', 'special-quota', 2),
        ('budget', 'separate-quota', 2), ('budget', 'target-quota', 3),
        ('paid', 'general', 10)]
    paid_only = next(p for p in programmes
                     if p['code'] == '38.05.01' and p['study_form'] == 'full-time')
    assert paid_only['admission_totals'] == {'paid_total': 25}
    assert (paid_only['funding'], paid_only['seats']) == ('paid', 25)


def test_psu_2026_reviews_exclude_the_branch_and_note_the_unallocated_remainder():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-198'}
    assert set(reviews) == {
        'psu-bachelor-full-time-kcp-2026', 'psu-bachelor-extramural-kcp-2026',
        'psu-specialist-full-time-kcp-2026', 'psu-specialist-extramural-kcp-2026'}
    assert {key: (len(r['programs']), sum(len(p['groups']) for p in r['programs']),
                  sum(p['admission_totals'].get('budget_total') or 0 for p in r['programs']),
                  sum(p['admission_totals'].get('paid_total') or 0 for p in r['programs']))
            for key, r in reviews.items()} == {
        'psu-bachelor-full-time-kcp-2026': (56, 228, 1505, 671),
        'psu-bachelor-extramural-kcp-2026': (5, 5, 0, 220),
        'psu-specialist-full-time-kcp-2026': (12, 38, 212, 150),
        'psu-specialist-extramural-kcp-2026': (2, 2, 0, 68),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['url'] == review['final_url']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert 'СГПИ' not in review['review_method'] or 'excluded' in review['review_method']
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 75
    assert sum(p['admission_totals'].get('budget_total') or 0 for p in programmes) == 1717
    assert sum(p['admission_totals'].get('paid_total') or 0 for p in programmes) == 1109
    assert sum(len(p['groups']) for p in programmes) == 273
    exact = next(p for p in reviews['psu-bachelor-full-time-kcp-2026']['programs']
                 if p['code'] == '05.03.06'
                 and p['title'].startswith('Экология и природопользование'))
    assert exact['admission_totals'] == {
        'budget_total': 25, 'paid_total': 5, 'special_quota': 3,
        'separate_quota': 4, 'target_quota': 1}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 17), ('special-quota', 3), ('separate-quota', 4),
        ('target-quota', 1), ('general', 5)]
    assert all(set(p['admission_totals']) == {'paid_total'}
               for p in reviews['psu-bachelor-extramural-kcp-2026']['programs'])
    assert all('СГПИ' not in p['title'] for p in programmes)


def test_buryat_bsu_2026_reviews_publish_first_year_places_and_quota_groups():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-27'}
    assert set(reviews) == {
        'bsu-bachelor-full-time-plan-2026', 'bsu-bachelor-part-time-plan-2026',
        'bsu-bachelor-extramural-plan-2026', 'bsu-specialist-full-time-plan-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'bsu-bachelor-full-time-plan-2026': (50, 820, 749, 185),
        'bsu-bachelor-part-time-plan-2026': (7, 0, 145, 7),
        'bsu-bachelor-extramural-plan-2026': (10, 64, 277, 19),
        'bsu-specialist-full-time-plan-2026': (5, 150, 235, 12),
    }
    for review in reviews.values():
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(p['groups'] for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 72
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1034
    assert sum(p['admission_totals']['special_quota'] for p in programmes) == 118
    assert sum(p['admission_totals']['target_quota'] for p in programmes) == 152
    assert sum(p['admission_totals']['separate_quota'] for p in programmes) == 118
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 1406
    exact = next(p for p in programmes
                 if p['code'] == '31.05.01' and p['title'] == 'Лечебное дело')
    assert exact['admission_totals'] == {
        'budget_total': 110, 'paid_total': 150, 'special_quota': 11,
        'separate_quota': 11, 'target_quota': 25}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 63), ('special-quota', 11), ('separate-quota', 11),
        ('target-quota', 25), ('general', 150)]
    paid_only = next(p for p in programmes
                     if p['code'] == '09.03.02' and p['study_form'] == 'full-time'
                     and p['admission_totals']['budget_total'] == 0)
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 100
    part_time = next(p for p in programmes
                     if p['code'] == '37.03.01' and p['study_form'] == 'part-time')
    assert part_time['admission_totals'] == {
        'budget_total': 0, 'paid_total': 25, 'special_quota': 0,
        'separate_quota': 0, 'target_quota': 0}


def test_togu_2026_reviews_keep_published_place_columns():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-288'}
    assert set(reviews) == {
        'togu-bachelor-full-time-places-2026', 'togu-bachelor-part-time-places-2026',
        'togu-bachelor-extramural-places-2026', 'togu-specialist-full-time-places-2026',
        'togu-specialist-extramural-places-2026',
    }
    assert {key: (len(r['programs']),
                  sum((p['admission_totals'] or {}).get('budget_total') or 0
                      for p in r['programs']),
                  sum((p['admission_totals'] or {}).get('paid_total') or 0
                      for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'togu-bachelor-full-time-places-2026': (59, 1179, 725, 233),
        'togu-bachelor-part-time-places-2026': (4, 32, 56, 13),
        'togu-bachelor-extramural-places-2026': (25, 315, 424, 93),
        'togu-specialist-full-time-places-2026': (7, 98, 95, 27),
        'togu-specialist-extramural-places-2026': (5, 40, 154, 14),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['url'] == review['final_url']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {review['study_form']}
        assert all(set(p['admission_totals']) == {
            'budget_total', 'paid_total', 'target_quota',
            'special_quota', 'separate_quota'} for p in review['programs'])
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 100
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1664
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 1454
    assert sum(len(p['groups']) for p in programmes) == 380
    exact = next(p for p in programmes
                 if p['code'] == '05.03.06' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 25, 'paid_total': 5, 'target_quota': 2,
        'special_quota': 3, 'separate_quota': 3}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 17), ('special-quota', 3), ('separate-quota', 3),
        ('target-quota', 2), ('general', 5)]
    paid_only = next(p for p in programmes
                     if p['code'] == '01.03.04' and p['study_form'] == 'full-time')
    assert paid_only['admission_totals'] == {
        'budget_total': 0, 'paid_total': 50, 'target_quota': 0,
        'special_quota': 0, 'separate_quota': 0}
    assert paid_only['funding'] == 'paid' and paid_only['seats'] == 50
    assert len(paid_only['groups']) == 1
    assert not any(p['code'] == '38.03.01' and p['study_form'] == 'full-time'
                   for p in programmes)
    assert not any(p['code'] == '40.03.01' and p['study_form'] == 'full-time'
                   for p in programmes)
    assert not any(p['code'] == '41.03.01' and p['study_form'] == 'full-time'
                   for p in programmes)
    assert not any(p['code'] == '44.03.05' and p['study_form'] == 'extramural'
                   and 'История. Обществознание' in p['title']
                   for p in programmes)


def test_vyatka_2026_reviews_read_full_time_place_columns():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-50'}
    assert set(reviews) == {
        'vyatka-bachelor-full-time-kcp-2026',
        'vyatka-specialist-full-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['target_quota'] for p in r['programs']),
                  sum(p['admission_totals']['special_quota'] for p in r['programs']),
                  sum(p['admission_totals']['separate_quota'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'vyatka-bachelor-full-time-kcp-2026': (41, 1239, 123, 140, 140, 573, 166),
        'vyatka-specialist-full-time-kcp-2026': (6, 113, 7, 13, 13, 122, 23),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['content_type'] == 'application/pdf'
        assert review['url'] == review['final_url']
        assert 'scanned first page' in review['review_method']
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
        assert {p['study_form'] for p in review['programs']} == {'full-time'}
        assert all(len(p['source_key']) <= 300 and len(p['title']) <= 300
                   for p in review['programs'])
    programmes = [p for r in reviews.values() for p in r['programs']]
    assert len(programmes) == 47
    assert sum(p['admission_totals']['budget_total'] for p in programmes) == 1352
    assert sum(p['admission_totals']['target_quota'] for p in programmes) == 130
    assert sum(p['admission_totals']['special_quota'] for p in programmes) == 153
    assert sum(p['admission_totals']['separate_quota'] for p in programmes) == 153
    assert sum(p['admission_totals']['paid_total'] for p in programmes) == 695
    assert sum(len(p['groups']) for p in programmes) == 189
    exact = next(p for p in programmes if p['code'] == '08.03.01')
    assert exact['admission_totals'] == {
        'budget_total': 66, 'paid_total': 10, 'target_quota': 1,
        'special_quota': 7, 'separate_quota': 7}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 51), ('special-quota', 7), ('separate-quota', 7),
        ('target-quota', 1), ('general', 10)]
    specialist = next(p for p in programmes if p['code'] == '10.05.02')
    assert specialist['admission_totals'] == {
        'budget_total': 30, 'paid_total': 10, 'target_quota': 1,
        'special_quota': 3, 'separate_quota': 3}
    assert [(g['category'], g['seats']) for g in specialist['groups']] == [
        ('general', 23), ('special-quota', 3), ('separate-quota', 3),
        ('target-quota', 1), ('general', 10)]


def test_kursk_2026_reviews_publish_per_form_rows():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-114'}
    assert set(reviews) == {'kursk-bachelor-plan-2026', 'kursk-specialist-plan-2026'}
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['target_quota'] for p in r['programs']),
                  sum(p['admission_totals']['special_quota'] for p in r['programs']),
                  sum(p['admission_totals']['separate_quota'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'kursk-bachelor-plan-2026': (77, 1014, 98, 127, 127, 1003, 285),
        'kursk-specialist-plan-2026': (3, 15, 0, 2, 2, 76, 6),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['content_type'] == 'text/html'
        assert review['url'] == review['final_url']
        assert len(review['original_sha256']) == 64
        assert [item['source_key'] for item in review['selection']] == [
            p['source_key'] for p in review['programs']]
    bachelor = reviews['kursk-bachelor-plan-2026']
    assert {p['study_form'] for p in bachelor['programs']} == {
        'full-time', 'part-time', 'extramural'}
    exact = next(p for p in bachelor['programs']
                 if p['code'] == '01.03.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 21, 'paid_total': 20, 'special_quota': 3,
        'separate_quota': 3, 'target_quota': 1}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 14), ('special-quota', 3), ('separate-quota', 3),
        ('target-quota', 1), ('general', 20)]
    specialist = reviews['kursk-specialist-plan-2026']
    exact = next(p for p in specialist['programs']
                 if p['code'] == '54.05.02' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 15, 'paid_total': 5, 'special_quota': 2,
        'separate_quota': 2, 'target_quota': 0}


def test_khakassia_2026_review_compensates_one_published_total():
    review = next(r for r in load_reviews() if r['university_id'] == 'miccedu-322')
    assert review['key'] == 'khakassia-bachelor-plan-2026'
    assert (len(review['programs']),
            sum(p['admission_totals']['budget_total'] for p in review['programs']),
            sum(p['admission_totals']['target_quota'] for p in review['programs']),
            sum(p['admission_totals']['special_quota'] for p in review['programs']),
            sum(p['admission_totals']['separate_quota'] for p in review['programs']),
            sum(p['admission_totals']['paid_total'] for p in review['programs']),
            sum(len(p['groups']) for p in review['programs'])) == (
        38, 657, 183, 74, 74, 420, 147)
    assert review['completeness'] == 'partial'
    assert review['content_type'] == 'text/html'
    assert review['url'] == review['final_url']
    assert '44.03.03' in review['review_method']
    assert not any(p['code'] == '44.03.03' for p in review['programs'])
    assert {p['study_form'] for p in review['programs']} == {
        'full-time', 'part-time', 'extramural'}
    exact = next(p for p in review['programs']
                 if p['code'] == '05.03.06' and p['study_form'] == 'full-time')
    assert exact['admission_totals'] == {
        'budget_total': 25, 'paid_total': 5, 'special_quota': 3,
        'separate_quota': 3, 'target_quota': 2}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 17), ('special-quota', 3), ('separate-quota', 3),
        ('target-quota', 2), ('general', 5)]


def test_spbgu_2026_reviews_publish_budget_and_paid_totals():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-1771'}
    assert set(reviews) == {
        'spbgu-bachelor-programs-2026', 'spbgu-specialist-programs-2026'}
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'spbgu-bachelor-programs-2026': (106, 2511, 2597, 0),
        'spbgu-specialist-programs-2026': (13, 260, 290, 0),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['content_type'] == 'application/pdf'
        assert review['url'] == review['final_url']
        assert 'quotas_bac_2026.pdf' in review['review_method']
        assert all(p['groups'] == [] for p in review['programs'])
        assert all(set(p['admission_totals']) == {'budget_total', 'paid_total'}
                   for p in review['programs'])
    bachelor = next(p for p in reviews['spbgu-bachelor-programs-2026']['programs']
                    if p['code'] == '01.03.01' and p['study_form'] == 'full-time')
    assert bachelor['admission_totals'] == {'budget_total': 55, 'paid_total': 9}
    specialist = next(p for p in reviews['spbgu-specialist-programs-2026']['programs']
                      if p['code'] == '01.05.01' and p['admission_totals']['budget_total'] == 20)
    assert specialist['admission_totals'] == {'budget_total': 20, 'paid_total': 5}


def test_msu_2026_reviews_exclude_branches_and_sum_quotas():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-1725'}
    assert set(reviews) == {'msu-bachelor-plan-2026', 'msu-specialist-plan-2026'}
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['target_quota'] for p in r['programs']),
                  sum(p['admission_totals']['special_quota'] for p in r['programs']),
                  sum(p['admission_totals']['separate_quota'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'msu-bachelor-plan-2026': (63, 2395, 45, 255, 255, 3056, 223),
        'msu-specialist-plan-2026': (21, 1543, 13, 161, 161, 709, 90),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['content_type'] == 'application/pdf'
        assert review['study_form'] == 'full-time'
        assert 'Филиал' in review['review_method']
        assert all(p['study_form'] == 'full-time' for p in review['programs'])
        assert not any('Филиал' in p['title'] for p in review['programs'])
        assert all(p['admission_totals']['budget_total']
                   >= (p['admission_totals']['special_quota']
                       + p['admission_totals']['separate_quota']
                       + p['admission_totals']['target_quota'])
                   for p in review['programs'])
    exact = next(p for p in reviews['msu-bachelor-plan-2026']['programs']
                 if p['code'] == '01.03.02' and 'вычислительной математики' in p['title'])
    assert exact['admission_totals'] == {
        'budget_total': 312, 'paid_total': 120, 'special_quota': 32,
        'separate_quota': 32, 'target_quota': 8}
    assert [(g['category'], g['seats']) for g in exact['groups']] == [
        ('general', 240), ('special-quota', 32), ('separate-quota', 32),
        ('target-quota', 8), ('general', 120)]
    specialist = next(p for p in reviews['msu-specialist-plan-2026']['programs']
                      if p['code'] == '31.05.01')
    assert specialist['admission_totals'] == {
        'budget_total': 58, 'paid_total': 72, 'special_quota': 6,
        'separate_quota': 6, 'target_quota': 0}


def test_zabgu_2026_reviews_keep_only_closing_rows():
    reviews = {r['key']: r for r in load_reviews() if r['university_id'] == 'miccedu-328'}
    assert set(reviews) == {
        'zabgu-bachelor-full-time-kcp-2026',
        'zabgu-specialist-full-time-kcp-2026',
    }
    assert {key: (len(r['programs']),
                  sum(p['admission_totals']['budget_total'] for p in r['programs']),
                  sum(p['admission_totals']['target_quota'] for p in r['programs']),
                  sum(p['admission_totals']['special_quota'] for p in r['programs']),
                  sum(p['admission_totals']['separate_quota'] for p in r['programs']),
                  sum(p['admission_totals']['paid_total'] for p in r['programs']),
                  sum(len(p['groups']) for p in r['programs']))
            for key, r in reviews.items()} == {
        'zabgu-bachelor-full-time-kcp-2026': (33, 826, 146, 93, 218, 447, 110),
        'zabgu-specialist-full-time-kcp-2026': (8, 153, 2, 18, 39, 44, 28),
    }
    for review in reviews.values():
        assert review['completeness'] == 'partial'
        assert review['content_type'] == 'application/pdf'
        assert review['study_form'] == 'full-time'
        assert review['url'] == review['final_url']
        assert all(p['study_form'] == 'full-time' for p in review['programs'])
    assert '09.03.01' in reviews['zabgu-bachelor-full-time-kcp-2026']['review_method']
    exact = next(p for p in reviews['zabgu-bachelor-full-time-kcp-2026']['programs']
                 if p['code'] == '09.03.01')
    assert exact['admission_totals'] == {
        'budget_total': 0, 'paid_total': 50, 'special_quota': 0,
        'separate_quota': 0, 'target_quota': 0}
    specialist = next(p for p in reviews['zabgu-specialist-full-time-kcp-2026']['programs']
                      if p['code'] == '08.05.01')
    assert specialist['admission_totals'] == {
        'budget_total': 20, 'paid_total': 5, 'special_quota': 2,
        'separate_quota': 5, 'target_quota': 0}
    assert [(g['category'], g['seats']) for g in specialist['groups']] == [
        ('general', 13), ('special-quota', 2), ('separate-quota', 5),
        ('general', 5)]


@pytest.mark.parametrize('level,form,expected', [
    ('bachelor', 'full-time', (45, 1013, 113, 113, 35, 534)),
    ('bachelor', 'extramural', (3, 0, 0, 0, 0, 48)),
    ('specialist', 'full-time', (6, 77, 9, 9, 1, 65)),
])
def test_sfedu_2026_rostov_reviews(level, form, expected):
    review, = [r for r in load_reviews() if r['key'] == f'sfedu-{level}-{form}-plan-2026']
    assert (review['university_id'], review['year'], review['level'], review['completeness']) == (
        'miccedu-337', 2026, level, 'partial')
    records = review['programs']
    totals = ('budget_total', 'special_quota', 'separate_quota', 'target_quota', 'paid_total')
    assert (len(records), *(sum(r['admission_totals'][key] for r in records) for key in totals)) == expected
    assert {r['study_form'] for r in records} == {form}
    assert [r['source_key'] for r in records] == [s['source_key'] for s in review['selection']]
    assert len({r['source_key'] for r in records}) == len(records)
    assert all(r['groups'] == [] for r in records)
    for field, value in (('year', 2027), ('university_id', 'miccedu-1507')):
        with pytest.raises(ValueError, match='catalog_university_scope_mismatch'):
            EXTRACTORS[review['extractor_version']](BeautifulSoup('', 'html.parser'), {**review, field: value})

@pytest.mark.parametrize('level,form,expected', [
    ('bachelor', 'full-time', (36, 150, 834, 56, 87, 93, 539)),
    ('bachelor', 'extramural', (8, 14, 90, 0, 0, 0, 161)),
    ('bachelor', 'part-time', (2, 2, 0, 0, 0, 0, 77)),
    ('specialist', 'full-time', (4, 16, 128, 1, 12, 12, 22)),
])
def test_tversu_2026_competition_totals(level, form, expected):
    review, = [r for r in load_reviews() if r['key'] == f'tversu-{level}-{form}-plan-2026']
    assert (review['university_id'], review['year'], review['level']) == ('miccedu-287', 2026, level)
    rows = review['programs']
    totals = ('budget_total', 'target_quota', 'special_quota', 'separate_quota', 'paid_total')
    groups = [g for row in rows for g in row['groups']]
    assert (len(rows), len(groups), *(sum(row['admission_totals'][k] for row in rows) for k in totals)) == expected
    assert {r['study_form'] for r in rows} == {form}
    assert [r['source_key'] for r in rows] == [s['source_key'] for s in review['selection']]
    assert len({g['id'] for g in groups}) == len(groups)
    for row in rows:
        for funding in ('budget', 'paid'):
            assert sum(g['seats'] for g in row['groups'] if g['funding'] == funding) == row['admission_totals'][funding + '_total']
    with pytest.raises(ValueError, match='catalog_university_scope_mismatch'):
        EXTRACTORS[review['extractor_version']](BeautifulSoup('', 'html.parser'), {**review, 'year': 2027})

@pytest.mark.parametrize('level,form,expected', [
    ('bachelor', 'full-time', (29, 126, 644, 113, 77, 77, 128)),
    ('bachelor', 'extramural', (4, 16, 106, 2, 12, 12, 15)),
    ('specialist', 'full-time', (5, 12, 28, 11, 3, 3, 109)),
    ('specialist', 'extramural', (2, 2, 0, 0, 0, 0, 100)),
])
def test_kalmgu_2026_main_plan_only(level, form, expected):
    review, = [r for r in load_reviews() if r['key'] == f'kalmgu-{level}-{form}-plan-2026']
    assert (review['university_id'], review['year'], review['level'], review['completeness']) == (
        'miccedu-92', 2026, level, 'partial')
    rows = review['programs']
    totals = ('budget_total', 'target_quota', 'special_quota', 'separate_quota', 'paid_total')
    groups = [g for row in rows for g in row['groups']]
    assert (len(rows), len(groups), *(sum(row['admission_totals'][k] or 0 for row in rows) for k in totals)) == expected
    assert {r['study_form'] for r in rows} == {form}
    assert [r['source_key'] for r in rows] == [s['source_key'] for s in review['selection']]
    assert len({g['id'] for g in groups}) == len(groups)
    assert all(r['code'] != '35.03.07' for r in rows)
    medicine = [r for r in rows if r['code'] == '31.05.01']
    if medicine:
        record, = medicine
        assert record['admission_totals']['budget_total'] is None
        assert record['admission_totals']['paid_total'] == 35

def test_ncfu_2026_uses_only_stavropol_full_time_budget_rows():
    review, = [r for r in load_reviews() if r['key'] == 'ncfu-bachelor-full-time-budget-2026']
    assert (review['university_id'], review['year'], review['level'], review['completeness']) == (
        'miccedu-266', 2026, 'bachelor', 'partial')
    rows = review['programs']
    totals = ('budget_total', 'target_quota', 'special_quota', 'separate_quota')
    groups = [g for row in rows for g in row['groups']]
    assert (len(rows), len(groups), *(sum(row['admission_totals'][k] or 0 for row in rows) for k in totals)) == (
        48, 169, 1626, 84, 172, 172)
    assert {r['study_form'] for r in rows} == {'full-time'}
    assert [r['source_key'] for r in rows] == [s['source_key'] for s in review['selection']]
    assert len({g['id'] for g in groups}) == len(groups)
    assert all(r['admission_totals']['paid_total'] is None for r in rows)
    assert any(r['admission_totals']['target_quota'] is None for r in rows)
    assert sum(g['seats'] for g in groups) == 1626

@pytest.mark.parametrize('level,form,expected', [
    ('bachelor', 'full-time', (29, 854, 94, 92, 92, 824)),
    ('bachelor', 'extramural', (18, 130, 9, 15, 15, 716)),
    ('bachelor', 'part-time', (6, 11, 0, 2, 2, 340)),
    ('specialist', 'full-time', (10, 134, 16, 17, 17, 221)),
    ('specialist', 'extramural', (4, 5, 0, 1, 1, 90)),
])
def test_kubstu_2026_reconciles_head_plan_by_level_and_form(level, form, expected):
    review, = [r for r in load_reviews() if r['key'] == f'kubstu-{level}-{form}-plan-2026']
    assert (review['university_id'], review['year'], review['level'], review['completeness']) == (
        'miccedu-108', 2026, level, 'partial')
    rows = review['programs']
    totals = ('budget_total', 'target_quota', 'special_quota', 'separate_quota', 'paid_total')
    assert (len(rows), *(sum(row['admission_totals'][k] or 0 for row in rows) for k in totals)) == expected
    assert {r['study_form'] for r in rows} == {form}
    assert [r['source_key'] for r in rows] == [s['source_key'] for s in review['selection']]
    assert len({r['source_key'] for r in rows}) == len(rows)
    assert all(not r['groups'] and 'граждан КНР' not in r['title'] for r in rows)
