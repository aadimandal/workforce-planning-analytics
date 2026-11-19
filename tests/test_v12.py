from dataclasses import replace
from io import BytesIO
import unittest
from unittest.mock import patch
import numpy as np
import pandas as pd
from practicum.stage2_engine import Settings,read_and_validate_panel
from practicum.sponsor_policy import validate_sponsor_settings
from practicum.vendor_neutral import synthetic_export,compile_interval_export
from practicum.v12_forecasting import feature_frames,predict_candidates,weighted_quantile,statistical_metrics
from practicum.v12_business import pareto_frontier,break_even,money
import test_sequential_v101 as fixtures

class V12Tests(unittest.TestCase):
    def setUp(self):
        self.settings=Settings(start='2026-10-05')
        self.raw=synthetic_export(self.settings)
        self.history=read_and_validate_panel(fixtures.history().to_csv(index=False).encode())[0]
    def compile(self,f=None,count=350):return compile_interval_export((self.raw if f is None else f).to_csv(index=False).encode(),self.settings,'facility-demo',count,self.history)
    def test_current_westfield_cap(self):
        with self.assertRaisesRegex(ValueError,'eight'):validate_sponsor_settings(replace(self.settings,capacity=9))
        self.assertIn('Hypothetical',validate_sponsor_settings(replace(self.settings,capacity=9),True))
    def test_minimum_and_ratio_ceiling(self):
        for s in [replace(self.settings,min_trainers=1),replace(self.settings,athletes_per_trainer=5)]:
            with self.assertRaises(ValueError):validate_sponsor_settings(s)
    def test_complete_export_and_numeric_membership(self):
        result=self.compile();self.assertEqual(len(result['panel']),336);self.assertEqual(result['membership_assumption'],350)
        self.assertTrue((result['panel'].active_members.dropna()==200).all())
        self.assertEqual(result['missing_historical_membership_months'],['2026-11'])
    def test_missing_interval_is_not_zero(self):
        with self.assertRaisesRegex(ValueError,'every'):self.compile(self.raw.iloc[1:])
    def test_duplicate_and_naive_timestamps(self):
        with self.assertRaisesRegex(ValueError,'Duplicate'):self.compile(pd.concat([self.raw,self.raw.iloc[:1]]))
        bad=self.raw.copy();bad['interval_start']=pd.to_datetime(bad.interval_start,utc=True).dt.tz_localize(None).astype(str)
        with self.assertRaisesRegex(ValueError,'offset'):self.compile(bad)
    def test_noninteger_negative_missing_demand(self):
        for value in [-1,.2,np.nan]:
            f=self.raw.copy();f['membership_athlete_load']=f.membership_athlete_load.astype(float);f.loc[0,'membership_athlete_load']=value
            with self.assertRaises(ValueError):self.compile(f)
    def test_unknown_historical_membership_is_not_fabricated(self):
        f=synthetic_export(Settings(start='2026-05-04'))
        result=compile_interval_export(f.to_csv(index=False).encode(),self.settings,'facility-demo',500,self.history)
        self.assertTrue(result['panel'].active_members.isna().all());self.assertEqual(result['membership_assumption'],500)
    def test_invalid_membership_input(self):
        for count in [0,-2,3.5,np.inf]:
            with self.assertRaises(ValueError):self.compile(count=count)
    def test_future_data_never_enters_feature_training(self):
        h,train,future=feature_frames(self.history,self.settings)
        self.assertTrue((h.block_start_dt<pd.Timestamp(self.settings.start)).all())
        self.assertTrue((future.membership_feature_source_month<pd.Timestamp('2026-10-01')).all())
    def test_future_outcome_changes_cannot_change_predictions(self):
        a,_=predict_candidates(self.history,self.settings,models=('recent_weighted',))
        changed=self.history.copy();changed.loc[changed.block_start_dt>=pd.Timestamp(self.settings.start),'core_registrations_load']=9999
        b,_=predict_candidates(changed,self.settings,models=('recent_weighted',))
        pd.testing.assert_frame_equal(a['recent_weighted'],b['recent_weighted'])
    def test_zero_wape_is_unavailable(self):
        f=pd.DataFrame(dict(actual=[0,0],point=[1,1],q80=[1,1],q90=[1,1],q95=[1,1]))
        self.assertIsNone(statistical_metrics(f)['wape'])
    def test_pareto_flags_dominated_only(self):
        f=pd.DataFrame(dict(modeled_cost_usd=[10,12,15],shortage_trainer_hours=[5,6,2]))
        self.assertEqual(pareto_frontier(f).dominated.tolist(),[False,True,False])
    def test_break_even_and_zero_contribution(self):
        self.assertEqual(break_even(500,20,100,3),dict(incremental_paid_bookings=25,incremental_retained_members=2))
        with self.assertRaises(ValueError):break_even(500,0,100,3)
    def test_financial_parsing_preserves_missing(self):
        s=money(pd.Series(['$1,200.50','(20.00)',None]));self.assertEqual(s.iloc[0],1200.5);self.assertEqual(s.iloc[1],-20);self.assertTrue(pd.isna(s.iloc[2]))

    def test_source_asof_cannot_be_future(self):
        f=self.raw.copy();f['source_as_of']='2099-01-01T12:00:00Z'
        with self.assertRaisesRegex(ValueError,'future'):self.compile(f)

    def test_current_month_membership_is_not_backfilled(self):
        f=synthetic_export(Settings(start='2026-09-07'),days=7)
        result=self.compile(f)
        self.assertTrue(result['panel'].active_members.isna().all())


if __name__=='__main__':unittest.main()
