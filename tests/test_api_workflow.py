import io
import json
import time
import threading
import unittest
import pandas as pd
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from backend.main import app, build_demand as original_build_demand, run_planning_workflow as original_workflow
from backend.verification_receipts import require_bound_receipt
from test_planning_engine_workflow import config, sample_demand
from planning_engine.workflow import run_planning_workflow, compare_planning_protection, write_plan_workbook


class ApiWorkflowTest(unittest.TestCase):
    def test_upload_plan_and_workbook(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        data = sample_demand().to_csv(index=False).encode()
        uploaded = client.post('/api/datasets', params={'workspace_id': workspace}, files={'file': ('demand.csv', io.BytesIO(data), 'text/csv')})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        dataset_id = uploaded.json()['id']
        revision = client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': dataset_id, 'config': config()}).json()['revision']
        settings = {'models': ['seasonal_median'], 'metric': 'wape', 'folds': 1, 'training_days': 14,
                    'evaluation_horizon_days': 7, 'forecast_days': 1, 'confidence_label': 'Typical'}
        request = {'dataset_id': dataset_id, 'workspace_id': workspace, 'revision': revision, 'config': config(), 'settings': settings}
        before_rejected_import = client.get(f'/api/workspaces/{workspace}').json()
        bad = client.post('/api/datasets', params={'workspace_id': workspace}, files={'file': ('bad.txt', b'x', 'text/plain')})
        self.assertEqual(bad.status_code, 400)
        self.assertEqual(client.get(f'/api/workspaces/{workspace}').json(), before_rejected_import)
        changed = {**request, 'config': {**config(), 'bucket_minutes': 60}}
        self.assertEqual(client.post('/api/jobs', json=changed).status_code, 409)
        created = client.post('/api/jobs', json=request)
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
        self.assertEqual(result['dataset_id'], dataset_id)
        self.assertEqual(result['dataset_revision'], request['revision'])
        self.assertEqual(result['config'], request['config'])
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
        selection, _ = run_planning_workflow(sample_demand(), config(), settings, lambda *_: None)
        _, expected = compare_planning_protection(sample_demand(), config(), selection, lambda *_: None)
        for label in ('Typical', 'Cautious', 'Conservative'):
            response = client.get(f'/api/jobs/{comparison_id}/scenarios/{label}')
            self.assertEqual(response.status_code, 200, response.text)
            scenario = response.json()
            direct = expected[label]
            self.assertEqual((scenario['comparison_id'], scenario['parent_job_id'], scenario['label']), (comparison_id, identifier, label))
            self.assertAlmostEqual(scenario['weighted_shortage'], direct['plan']['weighted_shortage'])
            self.assertAlmostEqual(scenario['estimated_labor_cost'], direct['plan']['estimated_labor_cost'])
            self.assertEqual(len(scenario['coverage']), len(direct['plan']['coverage']))
            for actual, predicted in zip(scenario['forecast'], direct['forecast']['prediction']):
                self.assertAlmostEqual(actual['prediction'], predicted)
            response = client.get(f'/api/jobs/{comparison_id}/scenarios/{label}/workbook')
            self.assertEqual(response.status_code, 200)
            actual_book = load_workbook(io.BytesIO(response.content), data_only=True)
            # Compare the exported schedule to the selected solve. Two independent
            # solves can reach the same objective with different shift assignments.
            selected_plan = {key: pd.DataFrame(scenario[key]) for key in ('coverage', 'shifts')}
            reference = write_plan_workbook(pd.DataFrame(scenario['forecast']), selected_plan)
            direct_book = load_workbook(io.BytesIO(reference), data_only=True)
            self.assertEqual(actual_book.sheetnames, direct_book.sheetnames + [
                "Planning run", "Summary", "Forecast data", "Role shifts", "Ordinary coverage", "Fixed coverage", "Shortages",
                "Decision verification"])
            canonical = client.get(f'/api/runs/{scenario["run_id"]}').json()
            receipt = canonical["decision_verification"]
            self.assertEqual(receipt, scenario["decision_verification"])
            self.assertEqual(require_bound_receipt(receipt, "role_capacity", canonical), receipt)
            self.assertEqual(receipt["version"], 3)
            exported_receipt = dict(list(actual_book["Decision verification"].values)[1:])
            for field in ("version", "workflow", "outcome", "eligible_for_approval", "input_fingerprint",
                          "result_fingerprint", "receipt_fingerprint"):
                self.assertEqual(exported_receipt[field], receipt[field])
            self.assertEqual(dict(actual_book["Planning run"].values)["Run ID"], scenario["run_id"])
            export_summary = dict(actual_book["Summary"].values)
            for metric in ("paid_hours", "active_hours", "estimated_labor_cost", "uncovered_worker_slots"):
                self.assertAlmostEqual(export_summary[metric], scenario["summary"][metric])
            self.assertEqual(client.get(scenario["download_url"]).content, response.content)
            for name in direct_book.sheetnames:
                self.assertEqual(list(actual_book[name].values), list(direct_book[name].values))
                self.assertEqual(actual_book[name].freeze_panes, 'A3')
                self.assertEqual(actual_book[name]['A1'].fill.fgColor, direct_book[name]['A1'].fill.fgColor)
                self.assertEqual(actual_book[name]['A3'].number_format, direct_book[name]['A3'].number_format)
        self.assertEqual(client.get(f'/api/jobs/{comparison_id}/scenarios/unknown').status_code, 404)

    def test_raw_mapping_and_invalid_input(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        raw = b'when,site,quantity\n2026-01-05 14:00,site_a,3\n'
        uploaded = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('raw.csv', raw, 'text/csv')})
        self.assertEqual(uploaded.status_code, 200, uploaded.text)
        mapping = {'raw_id': uploaded.json()['id'], 'workspace_id': workspace, 'candidate_revision': uploaded.json()['candidate_revision'], 'config': config(), 'timestamp_column': 'when',
                   'location_column': 'site', 'quantity_column': 'quantity'}
        mapped = client.post('/api/datasets/map', json=mapping)
        self.assertEqual(mapped.status_code, 200, mapped.text)
        self.assertEqual(mapped.json()['preview'][0]['demand_units'], 3)
        direct = original_build_demand(pd.read_csv(io.BytesIO(raw), dtype=str), 'when', 30, config(),
                                      location_column='site', quantity_column='quantity')['demand']
        self.assertEqual(mapped.json()['preview'], json.loads(direct.to_json(orient='records', date_format='iso')))
        old_candidate = mapped.json()['id']
        next_revision = client.post(f'/api/workspaces/{workspace}/invalidate-candidate').json()['candidate_revision']
        self.assertEqual(client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': old_candidate, 'config': config()}).status_code, 409)
        self.assertEqual(client.post('/api/datasets/map', json=mapping).status_code, 409)
        mapping['candidate_revision'] = next_revision
        mapping['config'] = {**config(), 'operating_hours': {str(d):'09:00-10:00' for d in range(7)}}
        outside = client.post('/api/datasets/map', json=mapping).json()
        self.assertFalse(outside.get('id'))
        self.assertEqual(outside['issues'][0]['demand_units'], 3)
        mapping['timestamp_column'] = 'missing'
        self.assertEqual(client.post('/api/datasets/map', json=mapping).status_code, 422)
        self.assertEqual(client.post('/api/datasets', params={'workspace_id': workspace}, files={'file': ('bad.txt', b'x', 'text/plain')}).status_code, 400)

    def test_ambiguous_dates_require_confirmation(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        upload = client.post('/api/raw-datasets', params={'workspace_id': workspace},
                             files={'file': ('raw.csv', b'when\n03/04/2026 14:00\n', 'text/csv')})
        mapping = {'raw_id': upload.json()['id'], 'workspace_id': workspace, 'candidate_revision': upload.json()['candidate_revision'], 'config': config(),
                   'timestamp_column': 'when', 'day_first': True}
        preview = client.post('/api/datasets/date-preview', json=mapping).json()
        self.assertTrue(preview['ambiguous'])
        self.assertTrue(preview['preview'][0]['parsed'].startswith('2026-04-03'))
        self.assertEqual(client.post('/api/datasets/map', json=mapping).status_code, 422)
        mapping['date_order_confirmed'] = True
        self.assertEqual(client.post('/api/datasets/map', json=mapping).status_code, 200)

    def test_rejection_summary_counts_records_with_multiple_errors_once(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        raw = b'when,site,qty\n2026-01-05 14:00,a,3\ninvalid,,-2\n2026-01-05 14:30,a,not-a-number\n'
        uploaded = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('raw.csv', raw, 'text/csv')}).json()
        response = client.post('/api/datasets/map', json={'raw_id': uploaded['id'], 'workspace_id': workspace,
            'candidate_revision': uploaded['candidate_revision'], 'config': config(), 'timestamp_column': 'when',
            'location_column': 'site', 'quantity_column': 'qty'})
        self.assertEqual(response.status_code, 200, response.text)
        report = response.json()
        self.assertEqual((report['total_rows'], report['accepted_rows'], report['invalid_rows']), (3, 1, 2))
        self.assertEqual(report['rejected_preview'][0]['record_number'], 2)
        self.assertEqual(len(report['rejected_preview'][0]['reasons']), 3)

    def test_rejection_report_pagination_filter_and_csv(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        raw = ('when,qty\n2026-01-05 14:00,1\n' + ''.join('2026-01-05 14:00,-1\n' for _ in range(135))).encode()
        uploaded = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('raw.csv', raw, 'text/csv')}).json()
        revision = uploaded['candidate_revision']
        mapping = {'raw_id': uploaded['id'], 'workspace_id': workspace, 'candidate_revision': revision,
                   'config': config(), 'timestamp_column': 'when', 'quantity_column': 'qty'}
        summary = client.post('/api/datasets/map', json=mapping).json()
        self.assertEqual((summary['total_rows'], summary['accepted_rows'], summary['invalid_rows']), (136, 1, 135))
        params = {'workspace_id': workspace, 'candidate_revision': revision, 'page': 3, 'page_size': 50}
        page = client.get(f"/api/raw-datasets/{uploaded['id']}/rejections", params=params).json()
        self.assertEqual((page['total'], len(page['items']), page['items'][0]['record_number']), (135, 35, 102))
        params.update(search='136', reason='Quantity must be a nonnegative number')
        params['page'] = 1
        self.assertEqual(client.get(f"/api/raw-datasets/{uploaded['id']}/rejections", params=params).json()['total'], 1)
        download = client.get(f"/api/raw-datasets/{uploaded['id']}/rejections.csv", params={'workspace_id': workspace, 'candidate_revision': revision})
        self.assertEqual(len(download.text.splitlines()), 136)
        self.assertIn("'-1", download.text)
        workbook_response = client.get(f"/api/raw-datasets/{uploaded['id']}/rejections.xlsx",
                                       params={'workspace_id': workspace, 'candidate_revision': revision})
        self.assertEqual(workbook_response.status_code, 200)
        workbook = load_workbook(io.BytesIO(workbook_response.content), data_only=False)
        sheet = workbook['Rejected records']
        self.assertEqual(sheet['A2'].data_type, 'n')
        self.assertEqual((sheet['C2'].value, sheet['C2'].data_type), ('-1', 's'))
        workbook.close()
        client.post(f'/api/workspaces/{workspace}/invalidate-candidate')
        self.assertEqual(client.get(f"/api/raw-datasets/{uploaded['id']}/rejections", params=params).status_code, 409)

    def test_mapping_revision_roundtrip_and_compatibility(self):
        client = TestClient(app)
        profile = {'version': 1, 'name': 'Sales', 'mapping': {'timestamp_column': 'when', 'quantity_column': 'qty'},
                   'dateFormat': 'Auto-detect mixed formats', 'dayFirst': False}
        created = client.post('/api/mappings', json=profile)
        self.assertEqual(created.status_code, 201, created.text)
        identifier = created.json()['id']
        self.assertEqual(client.get(f'/api/mappings/{identifier}').json()['profile'], profile)
        changed = {**profile, 'name': 'Updated'}
        self.assertEqual(client.put(f'/api/mappings/{identifier}', json={'revision': 1, 'profile': changed}).json()['revision'], 2)
        self.assertEqual(client.put(f'/api/mappings/{identifier}', json={'revision': 1, 'profile': profile}).status_code, 409)
        # Recover stale edits as a new profile without overwriting the newer revision.
        recovered = client.post('/api/mappings', json=profile)
        self.assertEqual(recovered.status_code, 201, recovered.text)
        self.assertNotEqual(recovered.json()['id'], identifier)
        self.assertEqual(recovered.json()['profile'], profile)
        self.assertEqual(client.get(f'/api/mappings/{identifier}').json()['profile'], changed)
        workspace = client.post('/api/workspaces').json()['id']
        raw = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('raw.csv', b'when\n2026-01-05 14:00\n', 'text/csv')}).json()
        checked = client.post(f'/api/mappings/{identifier}/check', params={'workspace_id': workspace, 'raw_id': raw['id']}).json()
        self.assertFalse(checked['compatible'])
        self.assertEqual(checked['missing_columns'], ['qty'])

    def test_newer_upload_supersedes_old_raw_source(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        first = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('old.csv', b'when\n2026-01-05 14:00\n', 'text/csv')}).json()
        second = client.post('/api/raw-datasets', params={'workspace_id': workspace}, files={'file': ('new.csv', b'when\n2026-01-05 14:30\n', 'text/csv')}).json()
        request = {'raw_id': first['id'], 'workspace_id': workspace, 'candidate_revision': second['candidate_revision'],
                   'config': config(), 'timestamp_column': 'when'}
        self.assertEqual(client.post('/api/datasets/map', json=request).status_code, 409)
        self.assertEqual(client.post('/api/datasets/date-preview', json=request).status_code, 404)

    def test_mapping_invalidated_while_processing_never_becomes_candidate(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        uploaded = client.post('/api/raw-datasets', params={'workspace_id': workspace},
                               files={'file': ('raw.csv', b'when\n2026-01-05 14:00\n', 'text/csv')}).json()
        request = {'raw_id': uploaded['id'], 'workspace_id': workspace, 'candidate_revision': uploaded['candidate_revision'],
                   'config': config(), 'timestamp_column': 'when'}
        entered, proceed = threading.Event(), threading.Event()
        def delayed(*args, **kwargs):
            entered.set()
            if not proceed.wait(10):
                raise RuntimeError('test timed out')
            return original_build_demand(*args, **kwargs)
        with patch('backend.main.build_demand', side_effect=delayed), ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(client.post, '/api/datasets/map', json=request)
            try:
                self.assertTrue(entered.wait(10))
                client.post(f'/api/workspaces/{workspace}/invalidate-candidate')
            finally:
                proceed.set()
            self.assertEqual(future.result(timeout=10).status_code, 409)

    def test_running_job_keeps_original_data_and_configuration(self):
        client = TestClient(app)
        workspace = client.post('/api/workspaces').json()['id']
        first = sample_demand()
        uploaded = client.post('/api/datasets', params={'workspace_id': workspace},
                               files={'file': ('first.csv', first.to_csv(index=False).encode(), 'text/csv')}).json()
        initial_config = config()
        revision = client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': uploaded['id'], 'config': initial_config}).json()['revision']
        settings = {'models': ['seasonal_median'], 'metric': 'wape', 'folds': 1, 'training_days': 14,
                    'evaluation_horizon_days': 7, 'forecast_days': 1, 'confidence_label': 'Typical'}
        entered, proceed = threading.Event(), threading.Event()
        def delayed(demand, plan_config, plan_settings, progress):
            entered.set()
            if not proceed.wait(10):
                raise RuntimeError('test timed out')
            return original_workflow(demand, plan_config, plan_settings, progress)
        with patch('backend.main.run_planning_workflow', side_effect=delayed):
            created = client.post('/api/jobs', json={'dataset_id': uploaded['id'], 'workspace_id': workspace,
                                  'revision': revision, 'config': initial_config, 'settings': settings}).json()
            try:
                self.assertTrue(entered.wait(10))
                second = first.copy()
                second['demand_units'] = second['demand_units'] * 10
                replacement = client.post('/api/datasets', params={'workspace_id': workspace},
                    files={'file': ('second.csv', second.to_csv(index=False).encode(), 'text/csv')}).json()
                updated_config = {**initial_config, 'roles': [{**r, 'hourly_cost': r['hourly_cost'] * 2} for r in initial_config['roles']]}
                response = client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': replacement['id'], 'config': updated_config})
                self.assertEqual(response.status_code, 200, response.text)
            finally:
                proceed.set()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                job = client.get(f"/api/jobs/{created['id']}").json()
                if job['status'] in ('completed', 'failed'):
                    break
                time.sleep(.05)
            self.assertEqual(job['status'], 'completed', job)
            result = client.get(f"/api/jobs/{created['id']}/results").json()
        expected_selection, expected = original_workflow(first, initial_config, settings, lambda *_: None)
        self.assertEqual(result['dataset_id'], uploaded['id'])
        self.assertEqual(result['config'], initial_config)
        self.assertEqual(result['model'], expected_selection['model_name'])
        self.assertAlmostEqual(result['estimated_labor_cost'], expected['plan']['estimated_labor_cost'], places=6)

    def test_holt_winters_direct_and_api_workflows_match(self):
        client = TestClient(app)
        demand = sample_demand(28)
        settings = {'models': ['holt_winters'], 'metric': 'wape', 'folds': 1, 'training_days': 14,
                    'evaluation_horizon_days': 7, 'forecast_days': 2, 'confidence_label': 'Conservative'}
        expected_selection, expected = run_planning_workflow(demand, config(), settings, lambda *_: None)
        workspace = client.post('/api/workspaces').json()['id']
        upload = client.post('/api/datasets', params={'workspace_id': workspace},
                             files={'file': ('history.csv', demand.to_csv(index=False).encode(), 'text/csv')}).json()
        revision = client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': upload['id'], 'config': config()}).json()['revision']
        request = {'dataset_id': upload['id'], 'workspace_id': workspace, 'revision': revision, 'config': config(), 'settings': settings}
        identifier = client.post('/api/jobs', json=request).json()['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            job = client.get(f'/api/jobs/{identifier}').json()
            if job['status'] in ('completed', 'failed'):
                break
            time.sleep(.05)
        self.assertEqual(job['status'], 'completed', job)
        result = client.get(f'/api/jobs/{identifier}/results').json()
        self.assertEqual(result['model'], expected_selection['model_name'])
        self.assertEqual(result['model'], 'holt_winters')
        self.assertEqual(len(result['forecast']), len(expected['forecast']))
        for actual, original in zip(result['forecast'], expected['forecast'].to_dict('records')):
            self.assertAlmostEqual(actual['prediction'], original['prediction'], places=6)
            self.assertAlmostEqual(actual['point_prediction'], original['point_prediction'], places=6)
            self.assertEqual(actual['confidence_quantile'], 0.9)
            self.assertEqual(actual['confidence_source'], original['confidence_source'])
        self.assertAlmostEqual(result['estimated_labor_cost'], expected['plan']['estimated_labor_cost'], places=6)
        self.assertAlmostEqual(result['weighted_shortage'], expected['plan']['weighted_shortage'], places=6)
        automatic = {**settings, 'models': ['seasonal_median', 'holt_winters']}
        expected_auto, _ = run_planning_workflow(demand, config(), automatic, lambda *_: None)
        request['settings'] = automatic
        auto_id = client.post('/api/jobs', json=request).json()['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            auto_job = client.get(f'/api/jobs/{auto_id}').json()
            if auto_job['status'] in ('completed', 'failed'):
                break
            time.sleep(.05)
        self.assertEqual(auto_job['status'], 'completed', auto_job)
        auto_result = client.get(f'/api/jobs/{auto_id}/results').json()
        self.assertEqual(auto_result['model'], expected_auto['model_name'])
        self.assertEqual({row['model_name'] for row in auto_result['scorecard']}, {'holt_winters', 'seasonal_median'})
        request['settings'] = {**settings, 'models': []}
        self.assertEqual(client.post('/api/jobs', json=request).status_code, 422)

    def test_configuration_inspection_preserves_legacy_and_unknown_fields(self):
        client = TestClient(app)
        source = config()
        source['advanced_example'] = {'retained': True}
        source['role_definitions'] = {'first': {'name': 'worker', 'hourly_cost': 20,
            'maximum_headcount': 4, 'rule_type': 'ratio', 'demand_units_per_worker': 5}}
        response = client.post('/api/config/inspect', json={'config': source})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['config'], source)
        self.assertTrue(response.json()['legacy_role_definitions'])
        self.assertEqual(response.json()['effective_roles'][0]['role_id'], 'worker')
        invalid = {**source, 'bucket_minutes': 7}
        self.assertEqual(client.post('/api/config/inspect', json={'config': invalid}).status_code, 422)
        for fields in ({'closed_date_ranges': [{'start':'2026-01-03','end':'2026-01-01'}]},
                       {'special_operating_hours': {'2026-02-30':'09:00-17:00'}},
                       {'closed_dates': ''}, {'closed_weekdays': '01'},
                       {'special_operating_hours': {'20260103':'09:00-17:00'}},
                       {'location_overrides': {'east': {'closed_weekdays': [7]}}},
                       {'backtest_settings': {'models': 'holt_winters'}},
                       {'backtest_settings': {'folds': 1.5}}):
            with self.subTest(fields=fields):
                self.assertEqual(client.post('/api/config/inspect', json={'config': {**source, **fields}}).status_code, 422)
        for override in ({'coverage_rules': [{'role_id': 'missing', 'type': 'static', 'minimum_headcount': 1}]},
                         {'coverage_rules': [{'role_id': 'worker', 'type': 'ratio', 'demand_units_per_worker': 0}]},
                         {'coverage_rules': []}, {'operating_hours': {'0': '14:00-15:00'}}):
            bad = {**source, 'location_overrides': {'site_a': override}}
            self.assertEqual(client.post('/api/config/inspect', json={'config': bad}).status_code, 422)

    def test_legacy_calendar_configuration_roundtrip_reaches_workflow(self):
        client = TestClient(app)
        source = config()
        source['role_definitions'] = {
            'staff': {'name': 'worker', 'hourly_cost': 20, 'maximum_headcount': 4,
                      'rule_type': 'ratio', 'demand_units_per_worker': 5, 'future_role_option': 'retain'}}
        source['advanced_example'] = {'retained': [1, 2]}
        first = client.post('/api/config/inspect', json={'config': source})
        self.assertEqual(first.status_code, 200, first.text)
        edited = first.json()['config']
        edited['role_definitions']['staff']['hourly_cost'] = 34
        edited['closed_dates'] = ['2026-02-03']
        edited['special_operating_hours'] = {'2026-02-02': '14:00-15:00'}
        edited['fixed_coverage_windows'] = [{'name': 'Opening', 'start': '14:00', 'end': '15:00',
                                              'minimum_headcount': 1, 'eligible_roles': ['worker'], 'weekdays': [0]}]
        edited['location_overrides'] = {'site_a': {'coverage_rules': [{'role_id': 'worker', 'type': 'static',
                                                                       'minimum_headcount': 2}], 'extra': 'retain'}}
        exported = json.loads(json.dumps(edited))
        inspected = client.post('/api/config/inspect', json={'config': exported})
        self.assertEqual(inspected.status_code, 200, inspected.text)
        self.assertEqual(inspected.json()['config']['advanced_example'], {'retained': [1, 2]})
        self.assertEqual(inspected.json()['config']['role_definitions']['staff']['future_role_option'], 'retain')
        self.assertEqual(inspected.json()['effective_roles'][0]['hourly_cost'], 34)

        demand = sample_demand()
        settings = {'models': ['seasonal_median'], 'metric': 'wape', 'folds': 1, 'training_days': 14,
                    'evaluation_horizon_days': 7, 'forecast_days': 2, 'confidence_label': 'Typical'}
        selection, expected = run_planning_workflow(demand, exported, settings, lambda *_: None)
        workspace = client.post('/api/workspaces').json()['id']
        upload = client.post('/api/datasets', params={'workspace_id': workspace},
                             files={'file': ('demand.csv', demand.to_csv(index=False).encode(), 'text/csv')})
        self.assertEqual(upload.status_code, 200, upload.text)
        dataset_id = upload.json()['id']
        activation = client.post(f'/api/workspaces/{workspace}/activate', json={'dataset_id': dataset_id, 'config': exported})
        self.assertEqual(activation.status_code, 200, activation.text)
        created = client.post('/api/jobs', json={'dataset_id': dataset_id, 'workspace_id': workspace,
            'revision': activation.json()['revision'], 'config': exported, 'settings': settings})
        self.assertEqual(created.status_code, 202, created.text)
        job_id = created.json()['id']
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            status = client.get(f'/api/jobs/{job_id}').json()
            if status['status'] in ('completed', 'failed'):
                break
            time.sleep(.05)
        self.assertEqual(status['status'], 'completed', status)
        result = client.get(f'/api/jobs/{job_id}/results').json()
        self.assertEqual(result['config'], exported)
        self.assertEqual(result['model'], selection['model_name'])
        self.assertAlmostEqual(result['estimated_labor_cost'], expected['plan']['estimated_labor_cost'])
        self.assertEqual(len(result['forecast']), 2)
        self.assertTrue(all(row['bucket_start'].startswith('2026-02-02') for row in result['forecast']))


if __name__ == '__main__':
    unittest.main()
