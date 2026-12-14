import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_omgpu_cutoffs', ROOT / 'scripts/data/build_omgpu_cutoffs.py')
cutoffs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cutoffs)


def test_published_omgpu_cutoffs_rebuild_with_original_scope():
    raw = (cutoffs.ROOT / f'{cutoffs.SHA256}.html').read_bytes()
    dataset = cutoffs.build(raw)
    assert dataset == (cutoffs.ROOT / 'cutoffs.json').read_bytes()
    report = json.loads(dataset)
    assert report['trainingEligibleRows'] == 0
    assert [(row['studyForm'], row['publishedCutoffs']) for row in report['coverage']] == [
        ('full-time', 83), ('extramural', 30),
    ]
    bioecology, = (row for row in report['records'] if row['profile'] == 'Биоэкология')
    assert bioecology['budgetSeats'] == 18
    assert bioecology['cutoffScores'] == {'general': 160, 'target': None, 'special': None, 'contract': 137}
    assert bioecology['programmeCode'] is None and bioecology['competitionGroupId'] is None
    with pytest.raises(ValueError, match='SHA-256'):
        cutoffs.build(raw + b' ')
