from hashlib import sha256
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('build_passport', ROOT / 'scripts/data/build_historical_cutoff_passport.py')
passport = importlib.util.module_from_spec(spec)
spec.loader.exec_module(passport)


def test_passport_counts_unique_university_campaigns_and_pins_evidence():
    rebuilt = passport.build()
    assert rebuilt == (passport.ROOT / 'historical-cutoff-passport.json').read_bytes()
    report = json.loads(rebuilt)
    assert report['universitiesWithPublishedCutoffEvidence'] == 4
    assert report['distinctUniversityCampaigns'] == 15
    assert report['verifiedTrainingGroups'] == 0
    assert sum(report['universitiesByCampaign'].values()) == 15
    for artifact in report['inputs']:
        assert sha256((passport.ROOT / artifact['path']).read_bytes()).hexdigest() == artifact['sha256']
