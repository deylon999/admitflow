import importlib.util
import json
from pathlib import Path
import shutil

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_rudn_cutoffs', ROOT / 'scripts/data/build_rudn_cutoffs.py')
rudn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rudn)


@pytest.mark.skipif(shutil.which('pdftotext') is None, reason='Poppler is required')
def test_rudn_original_reproduces_campaigns_and_financing():
    original = (rudn.ROOT / f'{rudn.DIGEST}.pdf').read_bytes()
    dataset = rudn.extract(original)
    assert dataset == json.loads((rudn.ROOT / 'cutoffs.json').read_bytes())
    assert dataset['coverage'] == {'2022': 29, '2023': 33, '2024': 34, '2025': 34, '2026': 43}
    assert dataset['trainingEligibleRows'] == 0
    sample = next(row for row in dataset['records'] if row['sourceRow'] == 1)
    assert (sample['year'], sample['enrolledCount'], sample['cutoff']) == (2026, 23, 257)
    assert all(row['quota'] == 'general' and row['seats'] is None for row in dataset['records'])


def test_rudn_rejects_modified_pdf():
    with pytest.raises(ValueError, match='SHA-256'):
        rudn.extract(b'%PDF')
