from hashlib import sha256
import importlib.util
import json
from pathlib import Path

from app.catalog.program_catalog_import import load_catalog


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_passport', ROOT / 'scripts/data/build_historical_cutoff_passport.py')
passport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(passport)


def test_passport_counts_unique_university_campaigns_and_pins_evidence():
    rebuilt = passport.build()
    assert rebuilt == (passport.ROOT / 'historical-cutoff-passport.json').read_bytes()
    report = json.loads(rebuilt)
    assert report['universitiesWithPublishedCutoffEvidence'] == 6
    assert report['distinctUniversityCampaigns'] == 22
    assert report['verifiedTrainingGroups'] == 0
    assert sum(report['universitiesByCampaign'].values()) == 22
    for artifact in report['inputs']:
        assert sha256((passport.ROOT / artifact['path']).read_bytes()).hexdigest() == artifact['sha256']


def competition_ids(value):
    if isinstance(value, dict):
        if value.get('competitionGroupId') is not None:
            yield value['competitionGroupId']
        for field in value.values():
            yield from competition_ids(field)
    elif isinstance(value, list):
        for row in value:
            yield from competition_ids(row)


def test_cutoff_sources_confirm_universities_without_claiming_group_targets():
    catalog = load_catalog()
    report = json.loads(passport.build())
    linked_ids = {
        group_id
        for source in report['inputs']
        for group_id in competition_ids(json.loads((passport.ROOT / source['path']).read_bytes()))
    }
    assert {source['universityId'] for source in report['inputs']} <= catalog.by_id.keys()
    assert len(linked_ids) == report['verifiedTrainingGroups'] == 0


def test_adyg_orders_keep_additional_competitions_separate():
    folder = passport.ROOT / 'adyg-enrollment'
    initial = json.loads((folder / 'order-1875-2024.json').read_bytes())
    additional = json.loads((folder / 'order-1967-2024.json').read_bytes())
    assert additional['orderDate'] == '2024-08-28'
    assert additional['coverage'] == {'groups': 7, 'enrolled': 27}
    names = {row['competitionGroup'] for row in additional['records']}
    assert len(names) == 7 and all(name.endswith('_Доп') for name in names)
    assert names.isdisjoint(row['competitionGroup'] for row in initial['records'])


def test_adyg_part_time_and_extramural_orders_preserve_study_form():
    folder = passport.ROOT / 'adyg-enrollment'
    part_time = json.loads((folder / 'order-1876-2024.json').read_bytes())
    extramural = json.loads((folder / 'order-1877-2024.json').read_bytes())
    assert part_time['studyForm'] == 'part-time'
    assert extramural['studyForm'] == 'extramural'
    assert part_time['coverage'] == {'groups': 2, 'enrolled': 33}
    assert extramural['coverage'] == {'groups': 9, 'enrolled': 97}
    assert len({row['competitionGroup'] for order in (part_time, extramural) for row in order['records']}) == 11


def test_adyg_quota_orders_keep_seats_unknown():
    folder = passport.ROOT / 'adyg-enrollment'
    for number, quota, groups, enrolled in (
        ('1851', 'target', 8, 11),
        ('1853', 'special', 20, 33),
        ('1857', 'separate', 10, 12),
    ):
        order = json.loads((folder / f'order-{number}-2024.json').read_bytes())
        assert order['quota'] == quota
        assert order['coverage'] == {'groups': groups, 'enrolled': enrolled}
        assert all(row['seats'] is None and row['seatsRemaining'] is None for row in order['records'])


def test_adyg_august_quota_orders_keep_only_the_requested_order():
    folder = passport.ROOT / 'adyg-enrollment'
    separate = json.loads((folder / 'order-1961-2024.json').read_bytes())
    special = json.loads((folder / 'order-1963-2024.json').read_bytes())
    assert separate['quota'] == 'separate' and separate['coverage'] == {'groups': 1, 'enrolled': 2}
    assert [row['sourceTable'] for row in separate['records']] == [1]
    assert special['quota'] == 'special' and special['coverage'] == {'groups': 3, 'enrolled': 3}
    assert all(row['seatsRemaining'] == 0 for row in special['records'] + separate['records'])


def test_adyg_2023_does_not_fill_truncated_group_or_missing_seats():
    order = json.loads((passport.ROOT / 'adyg-enrollment/order-1725-2023.json').read_bytes())
    assert order['coverage'] == {'groups': 29, 'enrolled': 460, 'groupsWithTruncatedNames': 1}
    assert order['orderDate'] == '2023-08-09'
    assert all(row['sourceGroup'] != 17 and row['seats'] is None for row in order['records'])


def test_adyg_2023_extramural_orders_keep_dates_and_counts():
    folder = passport.ROOT / 'adyg-enrollment'
    for number, day, groups, enrolled in (('1727', '09', 5, 53), ('1738', '14', 1, 2)):
        order = json.loads((folder / f'order-{number}-2023.json').read_bytes())
        assert order['studyForm'] == 'extramural'
        assert order['orderDate'] == f'2023-08-{day}'
        assert order['coverage'] == {'groups': groups, 'enrolled': enrolled, 'groupsWithTruncatedNames': 0}


def test_adyg_2023_august_additional_order_keeps_two_complete_groups():
    order = json.loads((passport.ROOT / 'adyg-enrollment/order-1737-2023.json').read_bytes())
    assert order['orderDate'] == '2023-08-14'
    assert order['coverage'] == {'groups': 2, 'enrolled': 2, 'groupsWithTruncatedNames': 1}
    assert [row['minimumEnrolledScore'] for row in order['records']] == [154, 231]


def test_nstu_published_scores_reproduce_without_inventing_profile_cutoffs():
    spec = importlib.util.spec_from_file_location(
        "build_nstu_cutoffs", ROOT / "scripts/data/build_nstu_cutoffs.py",
    )
    nstu = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(nstu)

    original = (nstu.ROOT / f'{nstu.DIGEST}.html').read_bytes()
    report = nstu.extract(original)
    assert report == json.loads((nstu.ROOT / 'cutoffs.json').read_bytes())
    assert report['coverage']['publishedCutoffs'] == {'budget': 81, 'contract': 96}
    assert len(report['records']) == 98
    assert all('cutoffs' not in profile for row in report['records'] for profile in row['profiles'])
