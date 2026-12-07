import importlib.util
import json
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_kbsu_2020', ROOT / 'scripts/data/build_kbsu_2020.py')
kbsu = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kbsu)


def test_published_seats_and_ranges_rebuild_from_original():
    raw = (kbsu.ROOT / 'originals' / f'{kbsu.DIGEST}.pdf').read_bytes()
    result = kbsu.extract(raw)
    assert result == json.loads((kbsu.ROOT / 'seats-and-cutoffs-2020.json').read_bytes())
    assert result['coverage'] == {
        'programmeRows': 49,
        'numberingGaps': [13, 24, 46],
        'publishedRanges': {'totalBudget': 40, 'specialQuota': 23, 'targetQuota': 19},
    }
    assert result['trainingEligibleRows'] == 0
    maths = result['records'][0]['metrics']
    assert maths['totalBudget'] == {'publishedSeats': 20, 'minScore': 154, 'maxScore': 221}
    assert maths['targetQuota'] == {'publishedSeats': 0, 'minScore': None, 'maxScore': None}
    construction = next(row for row in result['records'] if row['publishedRowNumber'] == 10)
    assert construction['metrics']['targetQuota']['publishedSeats'] is None


def test_rejects_changed_original():
    with pytest.raises(ValueError, match='SHA-256'):
        kbsu.extract(b'%PDF')
