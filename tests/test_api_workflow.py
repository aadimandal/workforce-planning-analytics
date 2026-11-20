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


if __name__ == '__main__':
    unittest.main()
