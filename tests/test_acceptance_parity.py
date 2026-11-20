import unittest
import time
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
from fastapi.testclient import TestClient

from backend.main import app
from forecast_candidates import MODELS
from planning_engine.workflow import run_planning_workflow
from test_planning_engine_workflow import config, sample_demand


class PlanningParity(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.history = sample_demand(35)
        self.config = config()
        self.workspace = self.client.post('/api/workspaces').json()['id']
        upload = self.client.post('/api/datasets', params={'workspace_id': self.workspace},
                                  files={'file': ('demand.csv', self.history.to_csv(index=False), 'text/csv')})
        self.assertEqual(upload.status_code, 200, upload.text)
        self.dataset = upload.json()['id']
        self.revision = self.client.post(f'/api/workspaces/{self.workspace}/activate',
                                         json={'config': self.config, 'dataset_id': self.dataset}).json()['revision']

    def job(self, settings):
        created = self.client.post('/api/jobs', json={'workspace_id': self.workspace, 'revision': self.revision,
            'dataset_id': self.dataset, 'settings': settings, 'config': self.config})
        self.assertEqual(created.status_code, 202, created.text)
        route = '/api/jobs/' + created.json()['id']
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            status = self.client.get(route).json()
            if status['status'] in ('failed', 'completed'):
                return route, status
            time.sleep(.05)
        self.fail('Job remained pending: ' + str(status))

    def settings(self, model):
        return dict(models=[model], folds=1, training_days=14, evaluation_horizon_days=7,
                    metric='mae', forecast_days=2, confidence_label='Conservative')

    def test_all_candidates_with_binding_capacity_and_paid_buffers(self):
        # Both the static minimum and threshold apply. The role cap forces
        # unavoidable shortage, even though a manager is expensive to schedule.
        self.config['coverage_rules'].append(dict(role_id='manager', type='threshold', threshold=0, minimum_headcount=2))
        self.config['shift_constraints'].update(minimum_hours=1.5, maximum_hours=1.5,
            pre_shift_buffer_minutes=15, post_shift_buffer_minutes=15)
        for model in MODELS:
            with self.subTest(model=model):
                settings = self.settings(model)
                selection, direct = run_planning_workflow(self.history, self.config, settings, lambda *_: None)
                route, status = self.job(settings)
                self.assertEqual(status['status'], 'completed', status)
                result = self.client.get(route + '/results').json()
                self.assertEqual(result['model'], selection['model_name'])
                expected = direct['forecast'].set_index(['location_id', 'bucket_start']).sort_index()
                actual = pd.DataFrame(result['forecast'])
                actual['bucket_start'] = pd.to_datetime(actual.bucket_start)
                actual = actual.set_index(expected.index.names).sort_index()
                pd.testing.assert_index_equal(actual.index, expected.index)
                # JSON serialization uses 10 significant decimal places.
                for column in ['prediction', 'point_prediction', 'confidence_adjustment', 'confidence_quantile']:
                    np.testing.assert_allclose(actual[column], expected[column], atol=1e-6, rtol=1e-8)
                self.assertTrue(actual.confidence_quantile.eq(.9).all())
                if model == 'quantile_hist_gradient_boosting':
                    np.testing.assert_allclose(actual.prediction, actual.prediction_q90)
                    self.assertTrue(actual.confidence_source.eq('direct_model_quantile').all())
                coverage = pd.DataFrame(result['coverage'])
                managers = coverage[coverage.role_id == 'manager']
                self.assertTrue(managers.required_headcount.eq(2).all())
                self.assertTrue(managers.scheduled_headcount.eq(1).all())
                self.assertEqual(result['weighted_shortage'], len(managers))
                for metric in ['weighted_shortage', 'estimated_labor_cost']:
                    self.assertAlmostEqual(result[metric], direct['plan'][metric], delta=1e-6)
                for shift in result['shifts']:
                    self.assertEqual(shift['paid_hours'], 1.5)
                    self.assertEqual(pd.Timestamp(shift['coverage_start']) - pd.Timestamp(shift['shift_start']), pd.Timedelta(minutes=15))
                    self.assertEqual(pd.Timestamp(shift['shift_end']) - pd.Timestamp(shift['coverage_end']), pd.Timedelta(minutes=15))

    def test_solver_termination_has_no_publishable_results(self):
        failed = SimpleNamespace(success=False, message='Synthetic termination')
        from staffing_optimizer import milp as real_milp
        for stage in (1, 2):
            with self.subTest(stage=stage):
                calls = []
                def solve(**kwargs):
                    calls.append(1)
                    return failed if len(calls) == stage else real_milp(**kwargs)
                with patch('staffing_optimizer.milp', side_effect=solve):
                    route, status = self.job(self.settings('seasonal_median'))
                self.assertEqual(len(calls), stage)
                self.assertEqual(status['status'], 'failed')
                self.assertEqual(self.client.get(route + '/results').status_code, 409)
                self.assertEqual(self.client.get(route + '/workbook').status_code, 409)
