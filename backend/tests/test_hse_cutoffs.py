import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_hse_cutoffs', ROOT / 'scripts/data/build_hse_cutoffs.py')
hse = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hse)


def test_hse_cutoffs_rebuild_with_campaign_scope():
    rebuilt = hse.build()
    assert rebuilt == (hse.ROOT / 'cutoffs.json').read_bytes()
    dataset = json.loads(rebuilt)
    assert dataset['universityId'] == 'miccedu-1766'
    assert dataset['trainingEligibleRows'] == 0
    assert {c['year']: c['coverage'] for c in dataset['campaigns']} == {
        2021: {'programmes': 44, 'budgetScores': 44, 'contractScores': 0},
        2022: {'programmes': 46, 'budgetScores': 45, 'contractScores': 0},
        2023: {'programmes': 46, 'budgetScores': 44, 'contractScores': 0},
        2024: {'programmes': 50, 'budgetScores': 48, 'contractScores': 0},
        2025: {'programmes': 71, 'budgetScores': 45, 'contractScores': 66},
    }
    for campaign, shared_rows in zip(dataset['campaigns'][:3], ({43, 44}, {44, 45, 46}, {44, 45, 46}), strict=True):
        assert {row['sourceRow'] for row in campaign['records']}.isdisjoint(shared_rows)
    for campaign in dataset['campaigns']:
        assert all(row[field] is None for row in campaign['records']
                   for field in ('competitionGroupId', 'quota', 'studyForm', 'seats'))


def test_hse_cutoffs_reject_changed_bytes():
    original = (hse.ROOT / f'{hse.SOURCES[2025]}.html').read_bytes()
    with pytest.raises(ValueError, match='SHA-256'):
        hse.extract(2025, original + b' ')
