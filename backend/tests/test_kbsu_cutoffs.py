import csv
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import shutil

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_kbsu_cutoffs', ROOT / 'scripts/data/build_kbsu_cutoffs.py')
cutoffs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cutoffs)


def test_pilot_pins_originals_and_published_cutoff_columns():
    root = cutoffs.ROOT
    passport = json.loads((root / 'passport.json').read_bytes())
    dataset = root / 'cutoffs.csv'
    assert sha256(dataset.read_bytes()).hexdigest() == passport['datasetSha256']
    assert passport['trainingEligibleRows'] == 0
    assert [(item['year'], item['labels']) for item in passport['coverage']] == [(2021, 72), (2022, 98), (2023, 105), (2025, 155)]
    for source in passport['sources']:
        original = root / 'originals' / (source['sha256'] + '.pdf')
        assert sha256(original.read_bytes()).hexdigest() == source['sha256']
    with dataset.open(encoding='utf-8', newline='') as stream:
        pediatrics = {row['published_column']: row for row in csv.DictReader(stream)
                      if row['year'] == '2025' and row['code'] == '31.05.02'}
    assert {column: int(row['cutoff_score']) for column, row in pediatrics.items()} == {
        'budget': 262, 'special': 228, 'separate': 250, 'target': 224, 'contract': 182,
    }
    with dataset.open(encoding='utf-8', newline='') as stream:
        special = [row for row in csv.DictReader(stream) if row['published_column'] == 'special_2022']
    with dataset.open(encoding='utf-8', newline='') as stream:
        pediatrics_2021 = {row['published_column']: row['cutoff_score'] for row in csv.DictReader(stream)
                           if row['year'] == '2021' and row['code'] == '31.05.02'}
    assert pediatrics_2021 == {'budget': '226', 'special': '225'}
    assert len(special) == 8
    assert all(row['year'] == '2022' and row['quota'] == '' for row in special)
    assert pediatrics['budget']['quota'] == ''
    assert pediatrics['contract']['funding'] == 'contract'


@pytest.mark.skipif(shutil.which('pdftotext') is None, reason='Poppler is required to reproduce the PDF layouts')
def test_pilot_rebuilds_byte_for_byte():
    for name, body in cutoffs.build(cutoffs.ROOT).items():
        assert (cutoffs.ROOT / name).read_bytes() == body
