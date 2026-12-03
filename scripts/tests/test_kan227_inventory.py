import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / 'scripts/data/kan227_national_inventory.py'


class Kan227InventoryTest(unittest.TestCase):
    def test_offline_limit_produces_bounded_registry_without_network(self):
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / 'inventory.json'
            result = subprocess.run(
                [sys.executable, str(SCRIPT), '--offline', '--limit', '5',
                 '--cache', str(Path(temporary) / 'cache'), '--output', str(output)],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(report['format'], 'admitflow-kan227-national-inventory-v1')
            self.assertEqual(report['registry']['denominator'], 785)
            self.assertEqual(report['registry']['scannedHeads'], 5)
            self.assertFalse(report['limits']['network'])
            self.assertEqual(len(report['institutions']), 5)
            self.assertTrue(all(row.get('state') for row in report['institutions']))
            self.assertNotIn('institutions', result.stdout)

    def test_pilot_ranking_is_deterministic_and_marks_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / 'inventory.json'
            output = Path(temporary) / 'pilots.json'
            source.write_text(json.dumps({
                'format': 'admitflow-kan227-national-inventory-v1',
                'generatedAt': '2026-12-03T00:00:00+00:00',
                'institutions': [{
                    'ogrn': '1', 'registryId': '1', 'name': 'Example', 'region': 'Region',
                    'requestedUrl': 'https://example.org/', 'state': 'discovered', 'score': 0,
                    'reasons': [], 'formatHints': ['spreadsheet-links'],
                    'reviewedProfiles': [{'sourceId': 'example'}],
                    'candidateLinks': [{'url': 'https://example.org/lists', 'label': 'Списки', 'score': 100}],
                }, {
                    'ogrn': '2', 'registryId': '2', 'name': 'No evidence', 'region': 'Region',
                    'requestedUrl': 'https://no.example.org/', 'state': 'unavailable',
                    'score': 0, 'reasons': [], 'formatHints': [], 'reviewedProfiles': [],
                    'candidateLinks': [],
                }],
            }), encoding='utf-8')
            result = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/qa/kan227_pilot_candidates.py'),
                 '--input', str(source), '--output', str(output), '--limit', '10'],
                cwd=ROOT, capture_output=True, text=True, timeout=60,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(output.read_text(encoding='utf-8'))
            self.assertEqual(report['format'], 'admitflow-kan227-pilot-candidates-v1')
            self.assertEqual(len(report['candidates']), 1)
            self.assertIn('reviewed-profile', report['candidates'][0]['reasons'])
            self.assertIn('list-label-link', report['candidates'][0]['reasons'])


if __name__ == '__main__':
    unittest.main()
