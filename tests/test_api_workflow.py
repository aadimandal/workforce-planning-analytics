import io
import time
import unittest

from fastapi.testclient import TestClient

from backend.main import app
from test_planning_engine_workflow import config, sample_demand


class ApiWorkflowTest(unittest.TestCase):
    def test_upload_plan_and_workbook(self):
        client = TestClient(app)
        data = sample_demand().to_csv(index=False).encode()
        uploaded = client.post('/api/datasets', files={'file': ('demand.csv', io.BytesIO(data), 'text/csv')})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        settings = {'models': ['seasonal_median'], 'metric': 'wape', 'folds': 1, 'training_days': 14,
                    'evaluation_horizon_days': 7, 'forecast_days': 1, 'confidence_label': 'Typical'}
        created = client.post('/api/jobs', json={'dataset_id': uploaded.json()['id'], 'config': config(), 'settings': settings})
        self.assertEqual(created.status_code, 202, created.text)
        identifier = created.json()['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status = client.get(f'/api/jobs/{identifier}').json()
            if status['status'] in ('completed', 'failed'):
                break
            time.sleep(.05)
        self.assertEqual(status['status'], 'completed', status)
        result = client.get(f'/api/jobs/{identifier}/results').json()
        self.assertEqual(result['model'], 'seasonal_median')
        self.assertTrue(result['coverage'])
        self.assertTrue(client.get(f'/api/jobs/{identifier}/workbook').content.startswith(b'PK'))
        comparison = client.post(f'/api/jobs/{identifier}/comparison')
        self.assertEqual(comparison.status_code, 202, comparison.text)
        comparison_id = comparison.json()['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status = client.get(f'/api/jobs/{comparison_id}').json()
            if status['status'] in ('completed', 'failed'):
                break
            time.sleep(.05)
        self.assertEqual(status['status'], 'completed', status)
        summary = client.get(f'/api/jobs/{comparison_id}/comparison').json()['summary']
        self.assertEqual([row['Planning protection'] for row in summary], ['Typical', 'Cautious', 'Conservative'])

    def test_raw_mapping_and_invalid_input(self):
        client = TestClient(app)
        raw = b'when,site,quantity\n2026-01-05 14:00,site_a,3\n'
        uploaded = client.post('/api/raw-datasets', files={'file': ('raw.csv', raw, 'text/csv')})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        mapping = {'raw_id': uploaded.json()['id'], 'config': config(), 'timestamp_column': 'when',
                   'location_column': 'site', 'quantity_column': 'quantity'}
        mapped = client.post('/api/datasets/map', json=mapping)
        self.assertEqual(mapped.status_code, 200, mapped.text)
        self.assertEqual(mapped.json()['preview'][0]['demand_units'], 3)
        mapping['timestamp_column'] = 'missing'
        self.assertEqual(client.post('/api/datasets/map', json=mapping).status_code, 422)
        self.assertEqual(client.post('/api/datasets', files={'file': ('bad.txt', b'x', 'text/plain')}).status_code, 400)


if __name__ == '__main__':
    unittest.main()
