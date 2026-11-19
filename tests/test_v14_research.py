"""Meaningful leakage, hard-constraint, economics and optional-package gates."""
from io import BytesIO
from dataclasses import replace
import json,unittest,zipfile
from unittest.mock import patch
import numpy as np
import pandas as pd
from practicum.provider_contract import Facility,provider_fixture
from practicum.commercial_package import accept_source,VERSION
from practicum.membership_intelligence import churn_feasibility,retention_economics,ADDITIONAL_TABLES
from practicum.location_planning import run_location_pipeline
from practicum.stage2_engine import Settings,read_and_validate_panel
from practicum.replanning_validation import history_digest,operating_slots
from test_provider_contract import history
from test_setup_v4 import DummyModel

def package(frame,optional=None,extra=None):
    b=BytesIO()
    with zipfile.ZipFile(b,'w',zipfile.ZIP_DEFLATED) as z:
        z.writestr('operating_history.csv',frame.to_csv(index=False))
        z.writestr('manifest.json',json.dumps(dict(schema_version=VERSION,location_id='westfield',timezone='America/Indiana/Indianapolis',export_cutoff='2026-11-02T00:00:00-05:00',dataset_kind='synthetic')))
        for name,f in (optional or {}).items():z.writestr(name+'.csv',f.to_csv(index=False))
        for name,value in (extra or {}).items():z.writestr(name,value)
    return b.getvalue()

class V14ResearchTests(unittest.TestCase):
    def test_no_membership_events_no_churn_fit(self):
        x=churn_feasibility(['payments','attendance']);self.assertFalse(x['predictive_churn_feasible'])
        self.assertFalse(churn_feasibility(['membership_episode','membership_status_event'])['predictive_churn_feasible'])
    def test_retention_economics_not_risk(self):
        x=retention_economics(10,80,500,100,2);self.assertEqual(x['conditional_net_benefit'],300);self.assertEqual(x['break_even_incremental_member_months'],6.25);self.assertEqual(x['required_incremental_retention_share'],.03125)
        self.assertIsNone(retention_economics(10,0,500)['break_even_incremental_member_months'])
        for v in [-1,np.inf]:
            with self.assertRaises(ValueError):retention_economics(v,10,20)
    def test_optional_missing_does_not_block_staffing(self):
        s=Settings(start='2026-11-02');f=provider_fixture(history(),s,cutoff='2026-11-02T00:00:00-05:00')
        x=accept_source(package(f),s);self.assertTrue(x['context']['modules']['staffing']);self.assertFalse(x['context']['modules']['predictive_churn'])
    def test_malformed_optional_is_disabled_not_staffing(self):
        s=Settings(start='2026-11-02');f=provider_fixture(history(),s,cutoff='2026-11-02T00:00:00-05:00')
        x=accept_source(package(f,{'credit_ledger':pd.DataFrame({'bad':[1]})}),s)
        self.assertTrue(x['context']['modules']['staffing']);self.assertFalse(x['context']['modules']['credits']);self.assertTrue(x['context']['optional_warnings'])
    def test_unsafe_zip_paths_fail_closed(self):
        s=Settings(start='2026-11-02');f=provider_fixture(history(),s,cutoff='2026-11-02T00:00:00-05:00')
        with self.assertRaises(ValueError):accept_source(package(f,extra={'../bad.csv':'bad'}),s)
    def test_optional_duplicate_keys_and_status_definitions(self):
        s=Settings(start='2026-11-02');f=provider_fixture(history(),s,cutoff='2026-11-02T00:00:00-05:00')
        credit=pd.DataFrame([dict(location_id='westfield',credit_event_id='fake1',subscription_id='synthetic-sub',effective_at='2026-10-01T00:00:00-04:00',recorded_at='2026-10-02T00:00:00-04:00',quantity=4,event_type='issued')])
        for bad in [pd.concat([credit,credit]),credit.assign(event_type='unsupported'),credit.assign(location_id='other')]:
            x=accept_source(package(f,{'credit_ledger':bad}),s);self.assertFalse(x['context']['modules']['credits'])
    def test_forward_scenario_preserves_history(self):
        h=history();original=h.copy(deep=True);raw=h.to_csv(index=False).encode();s=Settings(start='2026-11-02',stale_data_demo_override=True,compare_all_quantiles=False,compare_policies=False)
        with patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()),patch('practicum.backtest_athlete_quantile_load.build_quantile_model',return_value=DummyModel()):
            a=run_location_pipeline(s,raw,active_members=200);b=run_location_pipeline(s,raw,active_members=400)
        self.assertTrue((a['forecast'].q90==2).all());self.assertTrue((b['forecast'].q90==4).all());pd.testing.assert_frame_equal(h,original)
    def test_non_westfield_config_has_own_bounds(self):
        s=Settings(start='2026-11-02',capacity=6,min_trainers=1,hourly_rate=22,weekday_open=8,weekday_close=16,weekend_open=9,weekend_close=13,closed_dates=('2026-07-01',),compare_all_quantiles=False,compare_policies=False,stale_data_demo_override=True)
        stamps=operating_slots(s,'2026-01-05',301);h=pd.DataFrame(dict(block_start_dt=stamps,core_registrations_load=4,active_members=200,membership_change_1m=0,membership_change_3m=0,membership_change_6m=0))
        fixture=provider_fixture(h,s,Facility('facility-other','America/Chicago'),cutoff='2026-11-02T00:00:00-06:00')
        with patch('practicum.stage2_engine.build_quantile_model',return_value=DummyModel()):run=run_location_pipeline(s,fixture.to_csv(index=False).encode(),facility=Facility('facility-other','America/Chicago'))
        self.assertEqual(run['coverage'].scheduled_trainers.min(),1);self.assertLessEqual(run['coverage'].scheduled_trainers.max(),6)
        self.assertTrue(any('RESEARCH LOCATION' in w for w in run['warnings']))
    def test_other_facility_cannot_inherit_westfield_peak_rule(self):
        from practicum.location_planning import validate_facility_settings
        with self.assertRaisesRegex(ValueError,'Peak-ready'):validate_facility_settings(Settings(start='2026-11-02'),Facility('other'))
    def test_future_dst_ambiguous_calendar_is_rejected(self):
        from practicum.location_planning import validate_facility_settings
        s=Settings(start='2026-10-19',weekday_open=0,weekday_close=24,weekend_open=0,weekend_close=24,compare_policies=False)
        with self.assertRaisesRegex(ValueError,'DST'):validate_facility_settings(s,Facility('other','America/Chicago'))

if __name__=='__main__':unittest.main()
