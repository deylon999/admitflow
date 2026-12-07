import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_kbsu_2024', ROOT / 'scripts/data/build_kbsu_2024.py')
kbsu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kbsu)


def test_published_profiles_rebuild_from_original():
    raw = (kbsu.ROOT / 'originals' / f'{kbsu.DIGEST}.pdf').read_bytes()
    dataset = kbsu.extract(raw)
    assert dataset == json.loads((kbsu.ROOT / 'cutoffs-2024.json').read_bytes())
    assert dataset['coverage'] == {
        'profileRows': 53,
        'publishedScores': {'general': 44, 'special': 17, 'separate': 12, 'target': 14, 'contract': 43},
        'exclusions': {'score_row_without_explicit_identity': 1, 'page_with_different_grid': 1},
    }
    assert dataset['trainingEligibleRows'] == 0
    merged, = (row for row in dataset['records'] if (row['sourcePage'], row['sourceRow']) == (1, 12))
    assert merged['programmeCode'] == '04.03.01' and merged['programmeCodeSourceRow'] == 11
    assert all((row['sourcePage'], row['sourceRow']) != (3, 2) for row in dataset['records'])
    pediatrics, = (row for row in dataset['records'] if row['programmeCode'] == '31.05.02')
    assert pediatrics['cutoffs'] == {'general': 248, 'special': 187, 'separate': 180, 'target': 126, 'contract': 210}


def test_rejects_modified_pdf():
    with pytest.raises(ValueError, match='SHA-256'):
        kbsu.extract(b'%PDF')
